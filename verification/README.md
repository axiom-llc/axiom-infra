# Public portfolio validation

At 3cd0387f009cbb8fce9b18148cf032af40d317fd the registry held 13 repository names, including archived component owners. Run 46516555773 failed inside the receipt generator when the demos transcriber imported PortAudio on a headless runner. Demos PR 8 corrected headless startup and exercised native capture on a virtual audio source.

The current public inventory has six active repositories. The workflow discovers membership and pins once per run, then both Python versions consume identical sibling revisions. It validates moved packages under their active owners. The previous Python 3.12 path ran the RAG, APEX and demos top-level suites twice. The revised path invokes each once on each interpreter. This removes three duplicated suite invocations per workflow run; wall-clock and financial savings require matched measurements. ASON and API retain their package tests and Harness now runs from the consolidated APEX tree. Blender and browser limitations remain explicit.

Run the native unit suite with the active APEX and RAG metadata available alongside Infra. Run the two receipt scenarios independently with:

    python verification/check.py simulation

The simulation creates a real temporary Git checkout, executes a harmless fixture from its pinned revision, then checks that a mismatched pin prevents execution. The public receipt covers registered public recipes. Restricted repositories and provider-backed or host-specific checks have separate verification boundaries.
