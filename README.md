# XY-Agent · 闲鱼电商运营 Agent

一套基于浏览器自动化 + RAG 的闲鱼（Goofish）店铺运营 Agent，覆盖 **自动选品 → 自动上架 → 智能客服** 全链路。配桌面 GUI，不写代码也能用。

> ⚠️ 仅供学习与个人效率研究。使用者需自行遵守闲鱼平台规则与相关法律，风险自负。

## 核心功能

### 🔍 自动选品
- 按关键词搜索闲鱼竞品，抓取标题/价格/图片/想要数/浏览数等
- 按「想要数 / 浏览数」指标过滤低质量商品

### 📦 自动上架
- 自动上传图片、填写描述、价格、发货方式
- **分类**：自动选「其他技能服务」（网页端可发布的类目）
- **计价方式**：自动选「元/次」
- **所在地**：搜索并选定目标大学城（可在 config 配置）
- **违禁词检测**：文本词典 + 视觉 API 图片 OCR 双层
- **去重**：URL 精确去重 + Jaccard 文本相似度去重

### 🤖 智能客服（RAG）
- 买家消息 → 本地知识库（ChromaDB + BGE-large-zh-v1.5 中文向量检索）
- **命中知识库直接返回话术（零 API 成本）**
- 未命中再调用 LLM（豆包 / DeepSeek 双兜底）生成回复
- 拟人化随机延时、负面情绪/超短消息识别、转人工关键词

## 技术栈
`Python` · `DrissionPage`（浏览器自动化）· `ChromaDB` + `BGE-large-zh-v1.5`（本地向量检索）· `豆包 / DeepSeek`（LLM）· `customtkinter`（GUI）· `APScheduler`（轮询调度）

## 目录结构
```
XY-Agent/
├── src/
│   ├── services/        # 核心服务：选品/上架/客服/浏览器/知识库
│   ├── gui/             # customtkinter 桌面控制台
│   ├── scheduler/       # 消息轮询调度
│   ├── main.py          # 程序入口（启动 GUI）
│   └── config.json      # 配置（git 忽略，从 config.example.json 复制）
├── build_kb.py          # 从 CSV 构建本地知识库
├── knowledge_base.example.csv  # 知识库 CSV 模板
├── config.example.json  # 配置模板
└── requirements.txt
```

## 快速开始

### 1. 安装依赖
```bash
pip install -r requirements.txt
```
> 首次构建知识库会自动下载 BGE-large-zh-v1.5 模型（约 1.3GB）。

### 2. 配置
```bash
cp config.example.json config.json
cp src/config.example.json src/config.json
```
在 `src/config.json` 填写：
- `login.username` — 闲鱼账号（手机号）
- `ai_service.providers.doubao.api_key` / `deepseek.api_key` — LLM API Key
- `product.publish_location` — 上架的目标地点（如「北京大学」「广州大学城」）
- `product.default_price` — 兜底引流价（默认 9.9）
- `reply.system_prompt` — 客服 LLM 的系统提示词

### 3. 构建知识库
按 `knowledge_base.example.csv` 的格式（列：`intent_l1, intent_l2, question, answer`）准备你自己的话术 CSV，然后：
```bash
python build_kb.py 你的话术.csv      # 不传则用示例 CSV
```

### 4. 运行
```bash
cd src && python main.py
```
GUI 里勾选要跑的功能（商品发布 / 消息回复）、填搜索关键词 → 点「启动」→ **扫码登录**（首次扫码，之后 Cookie 自动复用免扫）→ Agent 自动运行。

## 配置说明（节选）
| 字段 | 说明 |
|------|------|
| `login.manual` | `true`=扫码登录（默认）；`false`=回退账密自动登录 |
| `product.publish_location` | 上架定位的目标地点关键词 |
| `product.default_price` | 对标商品无价格时的兜底价 |
| `rag.match_threshold` | 知识库命中阈值 |
| `ai_service.provider` | 主用 LLM（`doubao` / `deepseek`） |

## 注意事项
- **客服 LLM 的 prompt 文件需自备**：放在 `docs/`，文件名见 `src/services/reply_service.py`（仓库不含作者的私有话术/prompt）。
- 闲鱼网页版会不定期改版，导致部分 RPA 选择器失效，需对照实际页面维护 `src/services/product_service.py` 中的定位逻辑。
- `config.json`、`*.csv`（话术）、`src/data/`（Cookie 与向量库）均已在 `.gitignore` 中排除，请勿提交真实密钥 / 账号 / Cookie。

## License
MIT
