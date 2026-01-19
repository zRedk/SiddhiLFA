"""Project-level constants.

These defaults are copied from the Java LFA (Main.java) so the Python
implementation can work as a drop-in replacement.

If the surrounding pipeline expects different labels/formats, change them here
(or override via CLI options / env vars as you prefer).
"""

# Timezone
SYSTEM_TIMEZONE = "Europe/Rome"

# Paths / filenames
SCHEMA_FILE_PATH_DEFAULT = "schema.txt"

# Stream / event type naming (kept for compatibility)
DIAGNOSTIC_EVENT_TYPE_NAME = "DiagnosticEvent"

# Column names used by rules / outputs
CODE_FIELD_NAME = "Codice"
NAME_FIELD_NAME = "Nome"
DESCRIPTION_FIELD_NAME = "Descrizione"

MATCH_ID_FIELD_NAME = "Match-ID"
RULE_FIELD_NAME = "Regola"
ROLE_FIELD_NAME = "Ruolo"
OTHER_RULES_FIELD_NAME = "Altre regole"
OTHER_ROLES_FIELD_NAME = "Altri ruoli"

# Timestamp format used in the Java code for parsing inputs.
# NOTE: real logs may use a different representation; the Python coercer
# tries multiple common formats.
TIMESTAMP_FORMAT_JAVA = "yyyy-MM-dd HH:mm:ss.SSS"

# Value used to fill empty numeric fields, to avoid conversion failures.
EMPTY_VALUE_FOR_NUMERIC = "-9999.0"

# Role labels
PRIMARY_EVENT_LABEL = "PRIM"
SECONDARY_EVENT_LABEL = "SEC"
NO_PRIMARY_EVENT_LABEL = "NO-PRIM"
NEW_PRIMARY_EVENT_LABEL = "NEW-PRIM"
FILTERED_LABEL = "FILTERED"

# Siddhi app naming
SIDDHI_APP_NAME = "AID4TRAIN-LFA"
