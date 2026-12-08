# 畸形字节流对抗编解码台（bytefence）

## 所属领域与场景

- **所属领域：系统与存储**
- **子方向：畸形字节流对抗编解码**
- **产品：嵌套 TLV 容器 BF02 的投喂/解码/正式册/隔离草稿/内存稳定看板**
- **正交说明：与 `projects/42-siloflux`（筒仓探头分片）不同机理，不考仓温/切流**

## 一键起环境

```bash
cd projects/43-bytefence
docker compose up -d --build
```

浏览器访问 `http://127.0.0.1:14713` ，工号 **fence01** / 口令 **fence01**。

本地开发（推荐跑题反馈）：

```bash
cd projects/43-bytefence
pip install -r requirements.txt
set BYTEFENCE_DB=data/bytefence.sqlite
uvicorn backend.bytefence.app:app --reload --port 14711
python -m pytest
```

环境变量 `BYTEFENCE_DB` 默认本地 `data/bytefence.sqlite`；Compose 内为 `/data/bytefence.sqlite`。

## 页面

| 页面 | 说明 |
| --- | --- |
| 登录 | 编解码值班登录 |
| 样本投喂台 | 十六进制/Base64 样本追加投喂与目录夹具 |
| 解码预览 | TLV 树预览与整包一次写入 |
| 正式记录册 | 解码成功的正式业务记录 |
| 隔离草稿台 | 畸形样本拒写后的隔离痕迹 |
| 内存与稳定看板 | 解码堆、尖峰、首包与齐套绿 |

## 容器格式（BF02）

字节序均为大端（BE）：

| 偏移 | 长度 | 含义 |
| --- | ---: | --- |
| 0 | 4 | 魔数 ASCII `BF02` |
| 4 | 1 | `version` 版本号 |
| 5 | … | TLV 序列：`tag` u16、`len` u32、value 字节 |

可选标签：`0x0001` 载荷 JSON、`0x0002` 嵌套容器、`0x0003` deflate 包裹、`0x0004` 字典项、`0x0005` 字典引用（u16 id）、`0x0006` 前一值 CRC32、`0x0007` 对齐填充。

投喂：`POST /api/fence/ingest/chunk`，字段 `session_code`、`stream_id`、`body`（hex/base64）、`encoding`。合法帧写入 `official_records`；基础畸形拒收并记隔离/拒收，**进程不崩**（主链路已实现浅树解析与结构化拒写）。

## 深度炸弹当班口径（切口 3，已接主链路）

当班口径固定为 **乙路径**，同一进程内不改口：

- 嵌套深度超过当班阈值（`BYTEFENCE_SHIFT_MAX_DEPTH`，默认 12）即 **拒解**，不硬啃出半棵树。
- 超深样本只进 `isolated_drafts`，并挂入确认待办 `staged_confirmations`；**正式记录册在确认前零增**。
- 确认接口 `POST /api/fence/confirmations/confirm` 对炸弹树一律 `blocked`，**不得升正式**。
- 解码器对节点数、值字节、deflate 展开字节设硬预算，宽树/压缩炸弹超预算即拒，尖峰不越线。

相关接口：`GET /api/fence/shift/policy`、`GET /api/fence/confirmations`、`POST /api/fence/confirmations/confirm`、`POST /api/fence/codec/depth-bomb/limit`（及投喂/预览同阈值）。复现样本 `SMP-DEPTH-BOMB-03` 在样本目录。

## 主接口

- `GET /api/fence/health`
- `POST /api/fence/session/enter` / `leave`
- `GET /api/fence/samples`、`/sessions`、`/records`、`/isolated`、`/buffers`
- `POST /api/fence/ingest/chunk`、`/ingest/oneshot`、`/decode/preview`
- `GET /api/fence/perf/snapshot`

十五个切口见 [CUTS.md](./CUTS.md)。

## 种子

`fixtures/`：≥5 样本夹具（合法 + 多种畸形）、≥2 路解码会话、正式记录、隔离草稿、半包缓冲与内存快照种子行。