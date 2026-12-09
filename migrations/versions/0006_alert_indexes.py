"""Index replay alert ordering and active alert lookups."""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_alerts_run_detected", "alerts", ["run_id", "detected_index"])
    op.create_index("ix_alerts_run_status", "alerts", ["run_id", "status"])


def downgrade():
    op.drop_index("ix_alerts_run_status", table_name="alerts")
    op.drop_index("ix_alerts_run_detected", table_name="alerts")
