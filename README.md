# 综合性商业分析智能体（新能源汽车行业 · 比亚迪）

《人工智能原理与应用》课程大作业，选题三：综合性商业分析智能体（组合发明型）。
对象：**比亚迪（002594）新能源汽车业务**；证据集覆盖 2024/2025 年销量与份额、2019—2025 年经营数据、2024 年竞争格局与政策文件。

## 交付物

| 文件 | 说明 |
|---|---|
| `说明书_商业分析智能体.docx` / `.pdf` | 大作业说明书，含封面、任务书、任务完成对照、概念界定、7 个知识单元映射与知识体系图谱、8 张知识单元应用说明卡、算法流程与运行逻辑、场景应用、可行性验证与评估指标、参考文献、附录、AI 使用声明与审计表 |
| `results/` | `report.md`（分析报告）、`evaluation.json`（评估指标与测试记录）、`figures/`（图表） |
| `src/` | 智能体实现：`rag.py`（证据检索）、`agent.py`（规划/生成/规则/CF/图表/报告）、`collect_evidence.py`（证据采集）、`evaluate.py`（指标评估） |
| `data/` | `evidence/`（来源元数据 + 快照）、`facts/`（结构化指标表）、`memory/`（长期记忆） |
| `tests/` | 17 个测试用例（正常/边界/对抗/LLM 连通） |
| `docs/` | 任务计划、知识单元映射、设计说明 |
| `tools/` | `build_doc.py`（生成说明书）、`make_knowledge_map.py`、`make_flow.py` |

## 目录结构

```
docs/          设计文档、任务计划、知识单元映射
config/        配置模板（不含密钥）
data/evidence/ 证据库（来源元数据 + 快照）
data/facts/    结构化指标表（公司/行业/竞争格局）
src/           智能体源代码
tests/         测试用例与测试记录
tools/         文档与图表生成脚本
results/       分析报告、评估指标、图表
```

## 运行与部署

- Python 3.10+（本机使用 `11\链信3.0实验包\.venv` 的虚拟环境）
- 依赖：numpy、pandas、matplotlib、requests、pypdf（见 `requirements.txt`）
- 大模型：DeepSeek API（环境变量 `DEEPSEEK_API_KEY` 提供，`.env` 已在 `.gitignore` 中排除，不入库）
- 离线降级：未配置密钥时使用本地检索/规则模式

```powershell
# 采集证据（可重复、幂等）
python src/collect_evidence.py
# 运行评估指标
python src/evaluate.py
# 跑测试用例
python tests/test_cases.py
# 生成分析报告（demo）/ 交互追问
python src/agent.py --demo
python src/agent.py --interactive
# 重新生成说明书
python tools/build_doc.py
```

## 实测结果（见 results/evaluation.json）

| 指标 | 结果 |
|---|---|
| 检索命中率 hit@3 | 100%（10/10 条标注查询） |
| 证据覆盖率 | 100%（9/9 条核心结论带证据编号） |
| 数字可回溯率 | 100%（225/225 个数字可在证据/指标表中找到） |
| 规则一致率 | 83.3%（5/6，R6 被判为冲突并如实标注） |
| 追问引用率 | 3/3 |
| 时延 | 平均 3.38 s、最大 4.74 s |
| 测试用例 | 17/17 通过（正常 9、边界 4、对抗 3、LLM 连通 1） |

## 数据来源

17 份公开来源（A 级 4、B 级 11、C 级 2），详见 `data/evidence/index.json` 与说明书第八节；每条来源均记录发布主体、发布时间、链接、采集时间、可信度与抓取状态。E14（微信反爬）与 E15（PDF 未解析正文）在报告中显式标注「待核实」，不参与直接结论。

## AI 工具使用声明

本作品在编写过程中使用 DeepSeek Harness 编程助手（模型 deepseek-flash）与 DeepSeek Chat API（deepseek-chat）辅助生成代码、检索证据、构建报告与说明书；最终数值与结论均由本机脚本实际运行得到，可复现，详细问答与核验修正记录见说明书第十节「AI 使用声明与审计表」。

## 智能体架构图 / 功能清单

```
用户问题
  ├─ 第 2 章 搜索规划：A*（12 个子问题，h=未覆盖代价和）
  ├─ 第 5 章 证据检索：BM25 + 同义词 + 年份加权，per-source 去重
  ├─ 第 6 章 生成：证据约束 prompt → LLM（离线降级为检索摘要）
  ├─ 第 3 章 规则：6 条命题逻辑 IF-THEN，一致/冲突
  ├─ 第 4 章 不确定性：CF 传递/合成/降权，低 CF 标「待核实」
  ├─ 第 6 章 数字守卫：回答中的数字必须在证据/指标表中找到
  └─ 第 7 章 MDP 形式化 + 记忆：短期 16 条消息、长期 ltm.json
```
