#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地知识库服务 (ChromaDB + BGE-large-zh-v1.5)

兼容性修复：Mac M 系列 + Python 3.13 + PyTorch 2.10
"""

import logging
import os
import chromadb
from pathlib import Path
from typing import List, Dict, Optional
import numpy as np

logger = logging.getLogger(__name__)

from chromadb.config import Settings
from chromadb.api.types import EmbeddingFunction, Documents, Embeddings


def _patch_torch_load():
    """
    Patch torch.load 以禁用 mmap（解决 PyTorch 2.10+ 的兼容性问题）
    
    PyTorch 2.10 默认启用 mmap，但旧格式的 .bin 文件不支持
    """
    try:
        import torch
        _original_load = torch.load
        
        def _patched_load(*args, **kwargs):
            # 强制禁用 mmap
            kwargs['mmap'] = False
            # 允许加载旧格式
            if 'weights_only' not in kwargs:
                kwargs['weights_only'] = False
            return _original_load(*args, **kwargs)
        
        torch.load = _patched_load
        logger.debug("✅ 已 patch torch.load 禁用 mmap")
        return True
    except Exception as e:
        logger.warning(f"⚠️ patch torch.load 失败: {e}")
        return False


class BGEChineseEmbeddingFunction(EmbeddingFunction[Documents]):
    """
    BGE-large-zh-v1.5 中文 Embedding 函数
    """
    
    QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
    
    def __init__(self, model_name: str = "BAAI/bge-large-zh-v1.5", device: str = None):
        self.model_name = model_name
        self.model = None
        self.tokenizer = None
        self._use_sentence_transformers = False
        
        try:
            import torch
            
            # 自动检测设备
            if device is None:
                if torch.cuda.is_available():
                    device = "cuda"
                    logger.info("🚀 检测到 CUDA，使用 GPU 加速")
                elif hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
                    device = "mps"
                    logger.info("🍎 检测到 Apple Silicon，使用 MPS 加速")
                else:
                    device = "cpu"
                    logger.info("💻 使用 CPU 模式")
            
            self.device = device
            
            # 先 patch torch.load
            _patch_torch_load()
            
            # 尝试加载
            if self._try_sentence_transformers():
                return
            
            if self._try_transformers_direct():
                return
            
            raise RuntimeError("所有加载方法都失败了")
            
        except Exception as e:
            logger.error(f"❌ BGE 模型初始化失败: {e}")
            raise
    
    def _try_sentence_transformers(self) -> bool:
        """尝试使用 sentence-transformers 加载"""
        try:
            # 先 patch 再导入
            _patch_torch_load()
            
            from sentence_transformers import SentenceTransformer
            
            logger.info(f"📦 尝试使用 sentence-transformers 加载 {self.model_name}...")
            self.model = SentenceTransformer(self.model_name, device=self.device)
            self._use_sentence_transformers = True
            logger.info(f"✅ sentence-transformers 加载成功！维度: {self.model.get_sentence_embedding_dimension()}")
            return True
        except Exception as e:
            logger.warning(f"⚠️ sentence-transformers 加载失败: {e}")
            return False
    
    def _try_transformers_direct(self) -> bool:
        """直接使用 transformers 库加载"""
        try:
            import torch
            from transformers import AutoModel, AutoTokenizer, AutoConfig
            from huggingface_hub import hf_hub_download
            
            logger.info(f"📦 尝试使用 transformers 直接加载 {self.model_name}...")
            
            # 加载 tokenizer（这个没问题）
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            
            # 手动下载并加载模型权重
            try:
                # 优先尝试 safetensors
                model_path = hf_hub_download(self.model_name, "model.safetensors")
                from safetensors.torch import load_file
                state_dict = load_file(model_path)
                logger.info("📦 使用 safetensors 格式加载")
            except Exception:
                # 回退到 bin，手动禁用 mmap
                model_path = hf_hub_download(self.model_name, "pytorch_model.bin")
                logger.info(f"📦 使用 pytorch_model.bin 加载: {model_path}")
                
                # 关键：显式设置 mmap=False
                state_dict = torch.load(
                    model_path, 
                    map_location="cpu", 
                    weights_only=False,
                    mmap=False  # 显式禁用 mmap
                )
            
            # 创建模型结构
            config = AutoConfig.from_pretrained(self.model_name)
            self.model = AutoModel.from_config(config)
            
            # 加载权重
            self.model.load_state_dict(state_dict)
            self.model = self.model.to(self.device)
            self.model.eval()
            
            self._use_sentence_transformers = False
            
            # 测试
            test_emb = self._encode_with_transformers(["测试"])
            logger.info(f"✅ transformers 直接加载成功！维度: {len(test_emb[0])}")
            return True
            
        except Exception as e:
            logger.error(f"❌ transformers 直接加载失败: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def _encode_with_transformers(self, texts: List[str]) -> List[List[float]]:
        """使用 transformers 进行编码"""
        import torch
        
        encoded = self.tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=512,
            return_tensors="pt"
        )
        encoded = {k: v.to(self.device) for k, v in encoded.items()}
        
        with torch.no_grad():
            outputs = self.model(**encoded)
            embeddings = outputs.last_hidden_state[:, 0]
            embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
        
        return embeddings.cpu().numpy().tolist()
    
    def __call__(self, input: Documents) -> Embeddings:
        if self._use_sentence_transformers:
            embeddings = self.model.encode(
                input,
                normalize_embeddings=True,
                show_progress_bar=False
            )
            return embeddings.tolist()
        else:
            return self._encode_with_transformers(list(input))
    
    def encode_queries(self, queries: List[str]) -> List[List[float]]:
        queries_with_instruction = [f"{self.QUERY_INSTRUCTION}{q}" for q in queries]
        
        if self._use_sentence_transformers:
            embeddings = self.model.encode(
                queries_with_instruction,
                normalize_embeddings=True,
                show_progress_bar=False
            )
            return embeddings.tolist()
        else:
            return self._encode_with_transformers(queries_with_instruction)
    
    def encode_documents(self, documents: List[str]) -> List[List[float]]:
        if self._use_sentence_transformers:
            embeddings = self.model.encode(
                documents,
                normalize_embeddings=True,
                show_progress_bar=False
            )
            return embeddings.tolist()
        else:
            return self._encode_with_transformers(documents)


class KnowledgeBase:
    """本地向量知识库"""
    
    def __init__(self, persist_path: Optional[Path] = None, use_gpu: bool = True):
        if persist_path is None:
            current_file = Path(__file__).resolve()
            project_root = current_file.parent.parent
            self.persist_path = project_root / "data" / "chroma_db"
        else:
            self.persist_path = Path(persist_path)
            
        self.persist_path.mkdir(parents=True, exist_ok=True)
        
        device = None if use_gpu else "cpu"
        try:
            self.embedding_function = BGEChineseEmbeddingFunction(
                model_name="BAAI/bge-large-zh-v1.5",
                device=device
            )
        except Exception as e:
            logger.error(f"❌ BGE 模型初始化失败: {e}")
            logger.warning("⚠️ 回退到 ChromaDB 默认 Embedding（效果较差）")
            # 使用 ChromaDB 内置的默认 embedding 函数
            try:
                from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
                self.embedding_function = DefaultEmbeddingFunction()
                logger.info("✅ 已加载 ChromaDB 默认 Embedding (all-MiniLM-L6-v2)")
            except Exception as e2:
                logger.error(f"❌ 默认 Embedding 加载失败: {e2}")
                self.embedding_function = None
        
        try:
            self.client = chromadb.PersistentClient(
                path=str(self.persist_path),
                settings=Settings(anonymized_telemetry=False)
            )
            
            self.collection = self.client.get_or_create_collection(
                name="scripts",
                metadata={"hnsw:space": "cosine"},
                embedding_function=self.embedding_function
            )
            logger.info(f"✅ 本地知识库已加载，路径: {self.persist_path}")
            logger.info(f"📊 当前话术数量: {self.collection.count()}")
        except Exception as e:
            logger.error(f"❌ 知识库初始化失败: {e}")
            self.client = None
            self.collection = None

    def add_scripts(self, scripts: List[Dict]):
        if not self.collection or not scripts:
            return
            
        try:
            ids = [str(s["id"]) for s in scripts]
            documents = [s["user_question"] for s in scripts]
            metadatas = [{
                "intent_l1": s.get("intent_l1", ""),
                "intent_l2": s.get("intent_l2", "") or "",
                "answer": s.get("answer", "")
            } for s in scripts]
            
            self.collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
            logger.info(f"✅ 已更新 {len(scripts)} 条话术到本地知识库")
        except Exception as e:
            logger.error(f"❌ 添加话术失败: {e}")

    def search(self, query: str, n_results: int = 3) -> List[Dict]:
        if not self.collection:
            return []
            
        try:
            if self.embedding_function and hasattr(self.embedding_function, 'encode_queries'):
                query_embedding = self.embedding_function.encode_queries([query])[0]
                results = self.collection.query(
                    query_embeddings=[query_embedding],
                    n_results=n_results
                )
            else:
                results = self.collection.query(
                    query_texts=[query],
                    n_results=n_results
                )
            
            formatted_results = []
            if results["ids"]:
                count = len(results["ids"][0])
                for i in range(count):
                    distance = results["distances"][0][i]
                    similarity = 1 - distance
                    
                    formatted_results.append({
                        "id": results["ids"][0][i],
                        "document": results["documents"][0][i],
                        "metadata": results["metadatas"][0][i],
                        "distance": distance,
                        "similarity": round(similarity * 100, 2)
                    })
            
            return formatted_results
        except Exception as e:
            logger.error(f"❌ 检索失败: {e}")
            return []

    def search_with_threshold(self, query: str, n_results: int = 3, 
                              similarity_threshold: float = 0.6) -> List[Dict]:
        results = self.search(query, n_results)
        return [r for r in results if r.get("similarity", 0) >= similarity_threshold * 100]

    def clear(self):
        if not self.client:
            return
        try:
            self.client.delete_collection("scripts")
            self.collection = self.client.get_or_create_collection(
                name="scripts",
                metadata={"hnsw:space": "cosine"},
                embedding_function=self.embedding_function
            )
            logger.warning("⚠️ 本地知识库已清空")
        except Exception as e:
            logger.error(f"❌ 清空知识库失败: {e}")

    def count(self) -> int:
        if not self.collection:
            return 0
        return self.collection.count()
    
    def get_model_info(self) -> Dict:
        if self.embedding_function:
            if self.embedding_function._use_sentence_transformers:
                dim = self.embedding_function.model.get_sentence_embedding_dimension()
            else:
                test = self.embedding_function._encode_with_transformers(["test"])
                dim = len(test[0])
            return {
                "model_name": self.embedding_function.model_name,
                "device": self.embedding_function.device,
                "dimension": dim,
                "backend": "sentence-transformers" if self.embedding_function._use_sentence_transformers else "transformers",
                "query_instruction": self.embedding_function.QUERY_INSTRUCTION
            }
        else:
            return {
                "model_name": "ChromaDB Default (all-MiniLM-L6-v2)",
                "device": "cpu",
                "dimension": 384,
                "backend": "chromadb-default",
                "query_instruction": None
            }
