"""Pipeline version written to every record row and DeidentificationMethod (SPEC §5.2, §6.0).

Bump it whenever the allowlist, a redaction rule or an output column changes (TR-CC-01, TR-CC-03).
"""

# 0.2.4: lines struck through, strip re-OCR; 0.2.3: tighter mask (D-077); 0.2.2: age/sex kept (D-076)
PIPELINE_VERSION = "0.2.4"

APP_VERSION = "1.0.0"  # the release (VERSION file in the release package); not the pipeline version
