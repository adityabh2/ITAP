"""Product rename SkillOrbit -> Merit -> ITAP -> TALVO: unedited stored e-mail templates and the default sender name are
refreshed from either earlier name; templates an administrator customised are left alone."""
import pytest
from sqlalchemy import select

from app.models import EmailProviderSettings, EmailTemplate
from app.modules.notifications.service import DEFAULT_TEMPLATES, ensure_templates


@pytest.mark.parametrize("old", ["ITAP", "Merit", "SkillOrbit"])
def test_unedited_templates_are_renamed_and_custom_ones_kept(db, old):
    inv = db.scalar(select(EmailTemplate).where(EmailTemplate.code == "invitation"))
    reset = db.scalar(select(EmailTemplate).where(EmailTemplate.code == "password_reset"))
    _, subj, body, _ = DEFAULT_TEMPLATES["invitation"]
    assert "TALVO" in subj and "Merit" not in subj + body and "SkillOrbit" not in subj + body
    inv.subject, inv.body = subj.replace("TALVO", old), body.replace("TALVO", old)
    reset.subject = f"Our own {old} wording"
    db.add(EmailProviderSettings(host="smtp.test.local", sender_name=old, sender_email="x@test.local"))
    db.commit()

    ensure_templates(db)
    db.commit()
    assert (inv.subject, inv.body) == (subj, body)
    assert reset.subject == f"Our own {old} wording"
    assert db.scalar(select(EmailProviderSettings.sender_name)) == "TALVO"


def test_no_default_template_carries_an_old_product_name():
    for code, (_, subject, body, _) in DEFAULT_TEMPLATES.items():
        assert not any(old in subject + body for old in ("ITAP", "Merit", "SkillOrbit")), code
