# EU regulatory review: AI Act and Cyber Resilience Act

Status: preliminary review by the maintainer, 2026-12-21. This is not legal advice and does not state that JAMNIK complies with any law. It records what the official texts say, how they relate to JAMNIK as it is today, and what is still open. It replaces the secondary sources used for findings P-23 and P-24 in [PROVIDER-COMPLIANCE.md](../PROVIDER-COMPLIANCE.md).

## Sources

Every quote below comes from these documents. The texts were downloaded from the EU Publications Office on 2026-12-21.

| Document | Reference | Where |
| --- | --- | --- |
| AI Act | Regulation (EU) 2024/1689, OJ L 12.7.2024 | [ELI](http://data.europa.eu/eli/reg/2024/1689/oj) |
| Digital Omnibus on AI | Regulation (EU) 2026/1744 of 8 July 2026, OJ L 24.7.2026 | [ELI](http://data.europa.eu/eli/reg/2026/1744/oj) |
| Guidelines on the AI system definition | C(2025) 5053 final, 29.7.2025 | [Commission](https://digital-strategy.ec.europa.eu/en/library/commission-publishes-guidelines-ai-system-definition-facilitate-first-ai-acts-rules-application) |
| Guidelines on Article 50 transparency obligations | C(2026) 7702 final, 5.11.2026 | [Commission](https://digital-strategy.ec.europa.eu/en/policies/guidelines-transparency-ai-generated-content) |
| Cyber Resilience Act | Regulation (EU) 2024/2847, OJ L 20.11.2024 | [ELI](http://data.europa.eu/eli/reg/2024/2847/oj) |
| Commission guidance on the CRA | C/2026/6013, OJ C 17.11.2026 | [ELI](http://data.europa.eu/eli/C/2026/6013/oj) |

The Commission guidelines are not binding. Only the Court of Justice of the EU interprets the regulations authoritatively.

## The facts this review assumes

- JAMNIK is published under the MIT license by a natural person, free of charge, with no paid version, paid support, donations, account system, telemetry, or advertising.
- Offline, JAMNIK compiles a request into a spec with fixed rules written by people. It calls no model.
- When the user chooses, JAMNIK runs Claude Code or the Codex CLI, which the user installed and signed in to. Those tools call the providers' models. The agents produce code changes; JAMNIK's model-backed compile produces a spec in natural language.

If any of these facts changes, the conclusions below have to be reviewed again.

## AI Act

### Is JAMNIK an AI system?

Art. 3(1): "'AI system' means a machine-based system that is designed to operate with varying levels of autonomy and that may exhibit adaptiveness after deployment, and that, for explicit or implicit objectives, infers, from the input it receives, how to generate outputs such as predictions, content, recommendations, or decisions that can influence physical or virtual environments".

The definition guidelines (C(2025) 5053, para. 26 and 40) repeat recital 12: AI systems are distinct from "simpler traditional software systems or programming approaches and should not cover systems that are based on the rules defined solely by natural persons to automatically execute operations."

- Offline mode works by rules written by people, so it is likely outside the definition.
- With a model backend, JAMNIK sends prompts to the provider's agent and acts on its output. The guidelines do not address software that orchestrates another provider's AI system. **Open.**

### The open-source exclusion

Art. 2(12): "This Regulation does not apply to AI systems released under free and open-source licences, unless they are placed on the market or put into service as high-risk AI systems or as an AI system that falls under Article 5 or 50." The Digital Omnibus amends paragraphs 2 and 7 of Art. 2 and adds paragraph 13. It does not change paragraph 12.

- High-risk: a coding assistant is not among the Annex III uses. No Art. 5 practice applies.
- The exclusion therefore turns on Art. 50.

Recital 103 adds that AI components "provided against a price or otherwise monetised, including through the provision of technical support or other services … should not benefit from the exceptions provided to free and open-source AI components."

### Article 50(2): marking AI-generated content

Art. 50(2): "Providers of AI systems, including general-purpose AI systems, generating synthetic audio, image, video or text content, shall ensure that the outputs of the AI system are marked in a machine-readable format and detectable as artificially generated or manipulated." The obligation does not apply "to the extent the AI systems perform an assistive function for standard editing or do not substantially alter the input data provided by the deployer or the semantics thereof".

- It applies from 2 August 2026 (Art. 113).
- The Digital Omnibus adds Art. 111(4): systems placed on the market before 2 August 2026 must comply with Art. 50(2) "by 2 December 2026".

The Article 50 guidelines (C(2026) 7702) settle part of the question that P-23 left open:

- **Source code is outside Art. 50(2).** Para. 68: "the following content should be considered to fall outside the scope of Article 50(2) AI Act: … Source code understood as content written in a programming, scripting, markup, query or configuration language that is intended to be interpreted, compiled or executed by a computing system … This may also include natural-language comments and contextual information that form an integral part of the source code." The same paragraph also excludes JSON, YAML, configuration schemas, scripts, and machine-readable specifications.
- **Open-source components.** Para. 24: "providers of free and open-source AI components that cover software, data, models, tools, services or processes for customisation and integration into an AI system and that do not constitute in themselves (in part or in whole) an AI system, are not subject to the transparency obligations in Article 50 AI Act."
- **Relying on the model's marking.** Para. 74: a system provider "may rely on the marking solution implemented by an upstream model provider … to the extent that the marking solution is compliant with Article 50(2) AI Act", and stays responsible for showing compliance.
- **Standard editing.** Para. 90 defines it narrowly: "preparing existing content for publication or distribution … and does not involve generating new content."

Applied to JAMNIK:

| Output | Assessment |
| --- | --- |
| Code changes written by the agents | Source code, outside Art. 50(2) according to para. 68 of the guidelines |
| Offline spec | Produced by fixed rules, not by an AI system |
| Spec from a model-backed compile, and the agent's final report | Natural-language text read by the user. Whether JAMNIK is the "provider" of this output, or a component under para. 24, is **open**. Low exposure while JAMNIK is not placed on the market (below). |

### Placed on the market?

- Art. 3(9): "'placing on the market' means the first making available of an AI system … on the Union market".
- Art. 3(10): "'making available on the market' means the supply of an AI system … for distribution or use on the Union market in the course of a commercial activity, whether in return for payment or free of charge".
- Art. 3(3): a provider places a system on the market or puts it into service "under its own name or trademark, whether for payment or free of charge".

Whether publishing free MIT software on GitHub, with no monetisation, is "supply … in the course of a commercial activity" is not defined in the AI Act. The CRA guidance below treats the same words as excluding non-monetised open-source software, but that guidance is for the CRA. **Open.**

### Article 4: AI literacy

The Digital Omnibus replaced Art. 4. Providers and deployers "shall take measures to support the development of AI literacy of their staff and other persons dealing with the operation and use of AI systems on their behalf". JAMNIK has no staff. Its documents explain what the agents can do and where the limits are (SECURITY.md, docs/SECURITY-MODEL.md).

### Result for the AI Act

- No AI Act obligation identified for JAMNIK as published today. This rests on the open-source exclusion, the guidelines' exclusion of source code from Art. 50(2), and on JAMNIK not being placed on the market. Two points remain open: whether JAMNIK is an AI system when it orchestrates an agent, and who provides the natural-language text a model-backed compile produces.
- Before any commercial release, ask counsel about both points. If Art. 50(2) applies to the spec and report text, add a machine-readable marking to them, or rely on a compliant marking by the model provider (para. 74).

## Cyber Resilience Act

### Scope for open-source software

- Art. 3(48): "'free and open-source software' means software the source code of which is openly shared and which is made available under a free and open-source licence which provides for all rights to make it freely accessible, usable, modifiable and redistributable". MIT meets this description.
- Art. 3(22): "making available on the market" means supply "in the course of a commercial activity, whether in return for payment or free of charge".
- Recital 18: "the provision of products with digital elements qualifying as free and open-source software that are not monetised by their manufacturers should not be considered to be a commercial activity." Also: "the mere presence of regular releases should not in itself lead to the conclusion that a product with digital elements is supplied in the course of a commercial activity."
- Art. 3(14) defines an open-source software steward as "a legal person". JAMNIK's maintainer is a natural person, so the steward regime does not apply.

### The Commission's guidance (C/2026/6013, section 3.2)

- Para. 41 lists what counts as monetisation (from recital 15): charging a price, charging for technical support beyond cost recovery, monetising other services through the software, requiring personal data for unrelated purposes, or "accepting donations exceeding the costs".
- Para. 53: for a community version supplied free by a natural person, "the version provided for free (the community version) is not within the scope of the CRA."
- Para. 55: "The mere fact that a natural or legal person publishing a FOSS also offers paid support services related to it does not, as such, mean that the product with digital elements is supplied in the course of a commercial activity." Para. 56: the decisive factor is "whether access to the FOSS itself … including its maintenance, is conditioned on remuneration".
- Para. 58: a natural person who offers technical assistance "to cover their costs and obtain fair remuneration is not to be considered, on that basis alone, as placing that software on the EU market."
- Para. 61: "The mere fact of including a link to a donation platform … should not be viewed as an intention to make a profit". Also: "A FOSS supported only through donations is therefore unlikely to be considered to be placed on the market".

### Dates

Art. 71(2): the CRA applies from 11 December 2027. Art. 14 (reporting actively exploited vulnerabilities and severe incidents) applies from 11 September 2026, and Chapter IV from 11 June 2026.

### Result for the CRA

- JAMNIK as published today is not placed on the market within the CRA, according to recital 18 and the Commission guidance: it is free and open-source, published by a natural person, and not monetised.
- Monetisation changes this, depending on the model:
  - a paid version, or a free version that needs payment for access or maintenance: the paid product is in scope, with the full manufacturer obligations;
  - paid support or consulting around a free JAMNIK: not in scope on that basis alone (para. 55 to 58);
  - donations: unlikely to bring JAMNIK into scope (para. 61).
- Work already done towards CRA practice: a private vulnerability reporting channel and supported-versions policy (SECURITY.md), the dependency inventory and license gate (ADR 0013), the security model (docs/SECURITY-MODEL.md).
- Missing before a monetised release: a machine-readable SBOM, a conformity assessment, a declared support period, and a process for Art. 14 reporting.

## Changes to earlier findings

- P-23 said the Digital Omnibus was "not verified against the Official Journal". It is now verified: Regulation (EU) 2026/1744, OJ L 24.7.2026. The 2 December 2026 transition is in the new Art. 111(4).
- P-23 asked whether source code is "text content". The Article 50 guidelines exclude source code from Art. 50(2) (para. 68). The question remains open for the natural-language spec and report.
- P-24 cited only the Commission's web pages. It now rests on the regulation and the Commission guidance C/2026/6013.
