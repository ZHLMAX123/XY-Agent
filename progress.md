# 商品上架模块重构进度

## 目标
将 product_service.py (1911行单文件) 拆分为模块化结构，更新所有选择器，新增违禁词检测和文案去重。

## 模块划分

| 模块 | 文件 | 职责 | 状态 |
|------|------|------|------|
| M1 | `product_extractor.py` (686行) | 竞品信息提取：搜索+详情页抓取 | ✅ 完成 |
| M2 | `product_publisher.py` (275行) | 商品发布：导航+填表+上传+提交 | ✅ 完成 |
| M3 | `product_dedup.py` (177行) | 去重：URL去重+文案Jaccard相似度 | ✅ 完成 |
| M4 | `forbidden_words.py` (249行) | 违禁词：文案检测替换+图片OCR | ✅ 完成 |
| M5 | `product_models.py` (68行) | 数据结构：ProductInfo/CompetitorProductData | ✅ 完成 |
| M6 | `product_service_v5.py` (269行) | 主控：9步流程编排 | ✅ 完成 |

## DOM 选择器 (2026-03-30 验证)

详见 `docs/商品上架DOM选择器.md`

## 测试结果 (2026-03-30)

| 测试 | 结果 | 备注 |
|------|------|------|
| M3 去重 | ✅ URL去重+文案去重 | Jaccard bigram 阈值 0.85 |
| M4 违禁词 | ✅ 5/6 文案检测 + 替换 | "作业/考试" 需补到违禁词列表 |
| M1 竞品提取 | ✅ 标题/双价格/描述/图片/属性 | 修复了3个bug后通过 |
| M6 dry_run | ✅ 端到端流程 | 提取→去重→违禁词→下载→填表→[跳过发布] |

### 图片处理逻辑
- 下载竞品图片 → OCR 检查违禁词 → 违禁图丢弃
- 图片全部含违禁词时 → AI 生图 fallback (Gemini/豆包 Seedream)
- config.json 中 image_generation 配置为空位待填

## 约束

- 备份: v5_auto_reply/ 不动，改 src/services/
- 浏览器: DrissionPage + --no-proxy-server
- Chrome 端口: 9222
- 已登录账号: 正在码字的羊
