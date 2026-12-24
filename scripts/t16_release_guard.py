"""Fail-closed preconditions for the specifically authorized T16 candidate.

No CLI and no deployment side effects. Application identity must be independently
read from the live application's connection, not copied from a document target.
"""

from dataclasses import dataclass

CANDIDATE = "6c1f0d7a83b132f8688d1ee02b79636453013c66"
ARCHIVE_SHA256 = "430ce13e7f9bd5f2883f563cbd1c8ed93716fcc842ee89f5db0fccadbd434dce"


@dataclass(frozen=True)
class Target:
    uuid: str
    version: str
    port: int


TARGETS = {
    "saas": Target("ea3504ee-fb2d-11f0-8932-fa163e50f24d", "5.7.44-log", 3306),
    "bigfrontend": Target("7f678dcf-c5dd-11ec-9b10-0242ac110002", "8.0.13", 3306),
}


def verify_preconditions(
    connection,
    environment: str,
    *,
    application_identity: tuple,
    candidate: str,
    archive_sha256: str,
    backup_identity: tuple,
    restore_passed: bool,
    rollback_ready: bool,
    writers_paused: bool,
    saas_accepted: bool = False,
) -> dict:
    if environment not in TARGETS:
        raise ValueError("Unknown deployment environment")
    target = TARGETS[environment]
    expected = ("Sentiment_analysis", target.uuid, target.version, target.port)
    if application_identity != expected:
        raise ValueError("Live application database differs from the authorized target")
    if candidate != CANDIDATE or archive_sha256 != ARCHIVE_SHA256:
        raise ValueError("Candidate content mismatch")
    if backup_identity != expected or not restore_passed:
        raise ValueError("Verified recovery evidence does not cover the actual target")
    if not rollback_ready or not writers_paused:
        raise ValueError("Application rollback or maintenance condition missing")
    if environment == "bigfrontend" and not saas_accepted:
        raise ValueError("SaaS acceptance must precede bigfrontend")
    with connection.cursor() as cursor:
        cursor.execute("SELECT DATABASE(),@@server_uuid,@@version,@@port")
        if tuple(cursor.fetchone()) != expected:
            raise ValueError("Migration session identity mismatch")
        cursor.execute(
            "SELECT DATA_TYPE,IS_NULLABLE,COLUMN_DEFAULT FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='llm_usage_log' "
            "AND column_name='audit_json'"
        )
        column = cursor.fetchone()
        if column is not None and tuple(column) != ("json", "YES", None):
            raise ValueError("Existing audit_json definition mismatch")
    return {"identity": expected, "column_already_present": column is not None}
