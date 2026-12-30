# Source register

Planning references from 29 December 2026. Verification remains pending. Re-check the current guidance at implementation, deployment and each policy refresh. No commercial relationship, certification or tested compatibility is claimed.

## Data, geospatial and research

- [SimPy overview](https://simpy.readthedocs.io/en/stable/) for discrete-event time and agent processes.
- [OpenStreetMap licence](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), [Overpass API](https://overpass-api.de/api/interpreter), [OpenGeodata.NRW DVG2](https://www.opengeodata.nrw.de/produkte/geobasis/vkg/dvg/dvg2/) ([dl-de/zero-2-0](https://www.govdata.de/dl-de/zero-2-0)), and [GeoNames downloads](https://www.geonames.org/export/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) — verified in Phase 05 (2026-12-30 UTC) for bounded Münster–Dortmund administrative boundaries, regional road graph, curated public places, and separate international network endpoints. Review tile hosting separately.
- [PostGIS geography distance](https://postgis.net/docs/ST_Distance.html) and [MaxMind accuracy limits](https://support.maxmind.com/knowledge-base/articles/maxmind-geolocation-accuracy) for spatial operations and endpoint interpretation.
- [MapLibre GL JS](https://maplibre.org/maplibre-gl-js/docs/) for data layers and styles.
- [PaySim study](https://www.inderscience.com/info/inarticle.php?artid=93756) and [LANL events](https://csr.lanl.gov/data/cyber1/) for separate research comparisons.
- [TranAD](https://arxiv.org/abs/2201.07284) and [Anomaly Transformer](https://arxiv.org/abs/2110.02642) for methodological comparisons. Their benchmarks use different settings.
- [NIST AI RMF Playbook](https://airc.nist.gov/docs/AI_RMF_Playbook.pdf) for measurement and deployment risk.

## Harnesses, identity and software assurance

- [Codex project instructions](https://developers.openai.com/codex/guides/agents-md/), [Claude Code memory](https://code.claude.com/docs/en/memory) and [Antigravity rules](https://antigravity.google/docs/rules/) for client conventions.
- [Keycloak production configuration](https://www.keycloak.org/server/configuration) and [RFC 9470](https://www.rfc-editor.org/rfc/rfc9470.html) for authentication design. Test actual provider support before enabling a flow.
- [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling), [MCP security](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices) and [OWASP AI agent security](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html) for agent boundaries.
- [PyTorch security](https://github.com/pytorch/pytorch/security), [pip secure installs](https://pip.pypa.io/en/stable/topics/secure-installs/), [npm clean install](https://docs.npmjs.com/cli/commands/npm-ci/), [Docker build practices](https://docs.docker.com/build/building/best-practices/) and [GitHub attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) for supply-chain review.

## GRC and adoption

- [NIST OSCAL layers](https://pages.nist.gov/OSCAL/learn/concepts/layer/) and [assessment results](https://pages.nist.gov/OSCAL/learn/concepts/layer/assessment/assessment-results/) for future exchange mappings.
- [GDPR](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/), [EDPB guidance on DPIAs](https://www.edpb.europa.eu/sme/be-compliant/be-compliant_en) and [pseudonymisation](https://www.edpb.europa.eu/topics/ai-and-technology/anonymisation-pseudonymisation_en).
- [DORA](https://eur-lex.europa.eu/eli/reg/2022/2554/oj/eng), [payment authentication technical standards](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02018R0389-20230912) and [EBA guidance on monitoring](https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/2018_4090). Verify the rules actually in force for the relevant market and assessment date.
- [Tazama](https://www.tazama.org/products/fraud-detection-for-payment-switches/) provides one example of a self-hosted financial monitoring distribution model.
- The [private book index](BOOKS.md) records specific PDF pages and design implications without redistributing the sources.
