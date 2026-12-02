# Stage 5.5 official search pilot

Run on 2 December 2026 IST with GPT-6 Luna at low reasoning, a 25-second request timeout, and at most two hosted tool calls per turn. The three original public questions and the follow-up were development checks. The follow-up narrowed the Delhi case to the MCD jurisdiction after a citation-format fix. It is a functional recheck and is outside the locked acceptance set. [Turn records and usage](turns.json)

| Probe | Observed result | Elapsed |
| --- | --- | ---: |
| Birth certificate across Delhi jurisdictions | The provider supplied Markdown citation links with native annotations. The first adapter withheld the full response. The original response was excluded from the quality claims. | 10.015 s |
| Mumbai checklist applied to Bengaluru | The provider abstained. LokSetu avoided a wrong-jurisdiction endorsement. It did not find an applicable local checklist or return a useful handoff in this run. | 6.235 s |
| Property-tax appeal without a municipality | LokSetu asked which city or municipality applies and gave no route or deadline. | 3.640 s |
| MCD birth certificate follow-up | After the format fix, LokSetu returned two native official citations. The MCD services page supports the portal path and the registration guidance supports referring institutional births to the hospital. [MCD services](https://mcdonline.nic.in/portal/mService) · [MCD registration guidance](https://mcdonline.nic.in/rbd/web/citizen/info) | 4.672 s |

Four Responses requests and five hosted tool calls consumed 43,801 input and 760 output tokens. The standard-rate estimate is **USD 0.0547601** against the **USD 0.90** live-search allocation and **USD 3** cumulative demo cap. Actual invoicing and cache adjustments are provider-side. [Model pricing](https://developers.openai.com/api/docs/models/gpt-6-luna) · [Tool pricing](https://developers.openai.com/api/docs/pricing)

The formatter now extracts links only from accepted native citation metadata and presents source dates as retrieval dates. The source URL and citation checks are deterministic. Factual entailment, date applicability, and conflicts remain part of answer evaluation. Offline fixtures cover missing, fabricated and unconsulted citations, and provider failure. The small live smoke provides no coverage estimate or comparative result. Stage 8 uses fresh held-out items, including source conflicts and superseded guidance.
