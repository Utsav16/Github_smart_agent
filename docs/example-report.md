# Example report

This is real output from `repo-scout scout --no-judge`, run on 2026-12-20 without a GitHub token
or a Claude key. It shows the job-demand table, the topics gaining momentum, how the list was
narrowed, and the shortlist.

No model was asked in this run, so nothing is rated or picked. A full run adds a "Picks" section
with Claude's four ratings, its reasoning, the skills that are new for you and what you would
learn from each pick. The note near the end about code size is the GitHub rate limit for requests
without a token.

---

# repo-scout report, 2026-12-20

Shortlist only: 40 of 1,708 repositories found. No model was asked, so nothing is rated or picked.

## Job demand

Share of 707 job posts that name each skill, from Ask HN: Who is hiring? (December 2026), Ask HN: Who is hiring? (November 2026), Ask HN: Who is hiring? (October 2026) on Hacker News. The sample leans towards US and remote startup roles. Weight runs from 1.0 to 2.0 and scales how much a new skill counts in selection. Covered is how much of the skill your studied projects already hold (1.0 is one full project).

| Skill | Posts | Share | Weight | Covered |
| --- | ---: | ---: | ---: | ---: |
| LLM agents and tool use | 191 | 27.0% | 2.00 | 0.0 |
| Classical machine learning | 37 | 5.2% | 1.19 | 0.0 |
| Tool protocols (MCP) | 35 | 5.0% | 1.18 | 0.0 |
| AI coding tools | 34 | 4.8% | 1.18 | 0.0 |
| Data pipelines for AI | 29 | 4.1% | 1.15 | 0.0 |
| Evaluating LLM systems | 27 | 3.8% | 1.14 | 0.0 |
| Deep learning and model internals | 23 | 3.3% | 1.12 | 0.0 |
| MLOps and ML platforms | 18 | 2.5% | 1.09 | 0.0 |
| Retrieval-augmented generation | 18 | 2.5% | 1.09 | 0.0 |
| Computer vision | 17 | 2.4% | 1.09 | 0.0 |
| Inference optimisation and model serving | 17 | 2.4% | 1.09 | 0.0 |
| Multimodal and vision-language models | 13 | 1.8% | 1.07 | 0.0 |
| Knowledge graphs and graph retrieval | 11 | 1.6% | 1.06 | 0.0 |
| Time series and forecasting | 11 | 1.6% | 1.06 | 0.0 |
| Guardrails, safety and LLM security | 10 | 1.4% | 1.05 | 0.0 |
| On-device and edge AI | 10 | 1.4% | 1.05 | 0.0 |
| Embeddings and vector search | 10 | 1.4% | 1.05 | 0.0 |
| Fine-tuning and adapting models | 8 | 1.1% | 1.04 | 0.0 |
| Reinforcement learning | 8 | 1.1% | 1.04 | 0.0 |
| Prompt, context and structured-output engineering | 6 | 0.8% | 1.03 | 0.0 |
| Recommendation and ranking | 6 | 0.8% | 1.03 | 0.0 |
| Speech and voice AI | 6 | 0.8% | 1.03 | 0.0 |
| Image and video generation | 4 | 0.6% | 1.02 | 0.0 |
| Interpretability and explainability | 4 | 0.6% | 1.02 | 0.0 |
| Classic NLP and information extraction | 2 | 0.3% | 1.01 | 0.0 |
| LLM observability and LLMOps | 1 | 0.1% | 1.01 | 0.0 |

## Topics gaining momentum

Topics shared by fast-growing repositories from at least three owners, created in the last 365 days, and not yet in the skill map. They were searched as well.

| Topic | Young repos | Stars per day, summed | Examples |
| --- | ---: | ---: | --- |
| agent-skills | 27 | 7,867 | morluto/rea, DietrichGebert/ponytail, garrytan/gstack |
| dsh-plugin | 12 | 7,699 | deepseek-ai/deepseek-harness, morluto/rea, ccch1mneyyy/dsh-Go |
| dsh | 6 | 5,143 | deepseek-ai/deepseek-harness, ccch1mneyyy/dsh-Go, Ebony-Vinyl/dsh-our-free-model |
| deepseek-harness | 7 | 3,145 | ccch1mneyyy/dsh-Go, Ebony-Vinyl/dsh-our-free-model, tt-a1i/archify |
| openclaw | 16 | 3,073 | stablyai/orca, Graphify-Labs/graphify, paperclipai/paperclip |
| rea | 3 | 2,970 | morluto/rea, BaaRai/ARTEX, rohitg00/ai-engineering-from-scratch |
| security | 3 | 2,794 | morluto/rea, BaaRai/ARTEX, mukul975/Anthropic-Cybersecurity-Skills |
| html | 3 | 2,497 | morluto/rea, heygen-com/hyperframes, nexu-io/openmotion |

## How the list was narrowed

- Found by search: 1,708
- Screened out: 428 (no licence that clearly allows a copy: 315; link or resource list: 67; too large to copy: 38; template repository: 8)
- Shortlisted for a closer look: 40

## Shortlist

| Repository | Stars | Per day | Signal score | Found through |
| --- | ---: | ---: | ---: | --- |
| [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | 216,941 | 1132.9 | 1.00 | emerging:agent-skills, radar:ai-agents, radar:llm, rising:agents, rising:prompt-engineering, skill:agents, skill:prompt-engineering |
| [shap/shap](https://github.com/shap/shap) | 25,937 | 7.0 | 0.76 | skill:classical-ml, skill:interpretability |
| [D4Vinci/Scrapling](https://github.com/D4Vinci/Scrapling) | 110,013 | 137.9 | 1.00 | skill:mcp |
| [rtk-ai/rtk](https://github.com/rtk-ai/rtk) | 90,452 | 272.6 | 0.81 | radar:llm, skill:ai-coding-tools |
| [opendataloader-project/opendataloader-pdf](https://github.com/opendataloader-project/opendataloader-pdf) | 30,670 | 52.3 | 0.97 | emerging:html, skill:data-for-ai |
| [mikutyan4/P-Accept](https://github.com/mikutyan4/P-Accept) | 1,461 | 48.7 | 0.91 | rising:llm-evals, skill:llm-evals |
| [FlashML-org/FreeToken](https://github.com/FlashML-org/FreeToken) | 18,106 | 118.6 | 0.96 | rising:model-internals, skill:model-internals |
| [microsoft/agent-lightning](https://github.com/microsoft/agent-lightning) | 19,123 | 34.8 | 0.92 | skill:mlops, skill:reinforcement-learning |
| [thedotmack/claude-mem](https://github.com/thedotmack/claude-mem) | 123,532 | 259.7 | 1.00 | skill:agents, skill:rag |
| [Robbyant/lingbot-map](https://github.com/Robbyant/lingbot-map) | 19,660 | 79.0 | 0.96 | rising:computer-vision, skill:computer-vision |
| [FareedKhan-dev/kimi-k3-in-c](https://github.com/FareedKhan-dev/kimi-k3-in-c) | 13,413 | 95.0 | 0.95 | radar:deep-learning, radar:machine-learning, rising:inference-serving, rising:model-internals, skill:inference-serving, skill:model-internals |
| [StarTrail-org/PixelRAG](https://github.com/StarTrail-org/PixelRAG) | 11,476 | 55.9 | 0.95 | radar:ai, rising:multimodal, rising:rag, skill:multimodal |
| [KnowifyLab/Understand-Anything](https://github.com/KnowifyLab/Understand-Anything) | 97,124 | 346.4 | 1.00 | rising:knowledge-graphs, skill:knowledge-graphs |
| [influxdata/influxdb](https://github.com/influxdata/influxdb) | 31,869 | 6.6 | 0.76 | skill:time-series |
| [usestrix/strix](https://github.com/usestrix/strix) | 81,269 | 162.0 | 0.98 | emerging:security, skill:agents, skill:guardrails |
| [cactus-compute/cactus](https://github.com/cactus-compute/cactus) | 15,561 | 52.0 | 0.96 | radar:llm, rising:on-device-ai, skill:on-device-ai |
| [VectifyAI/PageIndex](https://github.com/VectifyAI/PageIndex) | 41,403 | 65.9 | 0.98 | skill:agents, skill:rag, skill:vector-search |
| [hiyouga/LlamaFactory](https://github.com/hiyouga/LlamaFactory) | 76,632 | 58.9 | 0.99 | skill:fine-tuning |
| [HKUDS/Game-Anything](https://github.com/HKUDS/Game-Anything) | 8,625 | 287.5 | 0.95 | rising:reinforcement-learning, skill:reinforcement-learning |
| [headroomlabs-ai/headroom](https://github.com/headroomlabs-ai/headroom) | 82,361 | 237.6 | 1.00 | radar:ai, radar:llm, rising:mcp, rising:prompt-engineering, rising:rag, skill:mcp, skill:prompt-engineering, skill:rag |
| [lancedb/lancedb](https://github.com/lancedb/lancedb) | 12,112 | 8.7 | 0.76 | skill:recsys, skill:vector-search |
| [bilibili/GPT-SoVITS](https://github.com/bilibili/GPT-SoVITS) | 64,733 | 60.5 | 0.98 | skill:speech-audio |
| [mudler/LocalAI](https://github.com/mudler/LocalAI) | 50,986 | 37.1 | 0.95 | skill:agents, skill:computer-vision, skill:generative-media |
| [lyramakesmusic/neuron-explorer](https://github.com/lyramakesmusic/neuron-explorer) | 2,104 | 34.9 | 0.86 | rising:interpretability, skill:interpretability |
| [hankcs/HanLP](https://github.com/hankcs/HanLP) | 36,555 | 8.2 | 0.78 | skill:nlp |
| [MakazhanAlpamys/Soup](https://github.com/MakazhanAlpamys/Soup) | 11,301 | 37.3 | 0.92 | radar:machine-learning, rising:fine-tuning, rising:llm-observability, skill:fine-tuning, skill:llm-observability |
| [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | 125,858 | 409.1 | 1.00 | emerging:agent-skills |
| [run-llama/llama_index](https://github.com/run-llama/llama_index) | 53,309 | 35.3 | 0.95 | skill:agents, skill:fine-tuning, skill:rag, skill:vector-search |
| [lightgbm-org/LightGBM](https://github.com/lightgbm-org/LightGBM) | 19,096 | 5.0 | 0.69 | skill:classical-ml |
| [Panniantong/Agent-Reach](https://github.com/Panniantong/Agent-Reach) | 122,363 | 408.6 | 1.00 | rising:mcp, skill:mcp |
| [bojieli/ai-agent-book](https://github.com/bojieli/ai-agent-book) | 61,809 | 132.2 | 0.67 | skill:ai-coding-tools, skill:multimodal, skill:rag, skill:reinforcement-learning |
| [datalab-to/marker](https://github.com/datalab-to/marker) | 41,303 | 36.0 | 0.94 | skill:data-for-ai |
| [ifixai-ai/iFixAi](https://github.com/ifixai-ai/iFixAi) | 47,458 | 200.3 | 0.86 | radar:ai, rising:llm-evals, skill:guardrails, skill:llm-evals |
| [xtekky/gpt4free](https://github.com/xtekky/gpt4free) | 67,235 | 49.4 | 0.85 | skill:model-internals |
| [apache/airflow](https://github.com/apache/airflow) | 47,995 | 11.2 | 0.82 | skill:mlops |
| [HKUDS/LightRAG](https://github.com/HKUDS/LightRAG) | 41,239 | 51.0 | 0.98 | skill:knowledge-graphs, skill:rag |
| [ultralytics/ultralytics](https://github.com/ultralytics/ultralytics) | 64,391 | 41.3 | 0.96 | skill:computer-vision |
| [jesdga95/basalt](https://github.com/jesdga95/basalt) | 8,773 | 117.6 | 0.95 | rising:inference-serving, skill:inference-serving |
| [ARahim3/DigUp](https://github.com/ARahim3/DigUp) | 7,085 | 97.5 | 0.92 | rising:multimodal, skill:multimodal |
| [gogoymh/ontology-anything](https://github.com/gogoymh/ontology-anything) | 1,402 | 46.7 | 0.73 | rising:knowledge-graphs, rising:multimodal, rising:nlp, skill:nlp |

## Notes

- Code size is known for 60 of 80 repositories only: GitHub rate limit reached on GET /repos/FlashML-org/FreeToken/languages; it resets in about 3581 s. Set GITHUB_TOKEN to raise the limit.

## Model usage

no model calls
