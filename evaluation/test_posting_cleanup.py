from evaluation.job_text_cleanup_audit import audit_cleaner
from evaluation.posting_cleanup import remove_boilerplate


def test_removes_exact_spans_and_preserves_real_duties():
    noisy = "Join a collaborative team.\n• Build forecasting jobs for monthly reporting.\nOnly shortlisted applicants will be notified."
    result = remove_boilerplate(noisy)
    assert result.text == "• Build forecasting jobs for monthly reporting."
    assert [item.reason for item in result.removed] == ["culture", "application_instructions"]
    assert all(noisy[item.start:item.end] == item.quote for item in result.removed)


def test_mixed_sentence_with_job_specific_content_is_preserved():
    source = ("Join a collaborative team to maintain distributed compute services. "
              "Partner with stakeholders to define DAX measures. "
              "Please apply online via the careers portal; applicants must hold security clearance.")
    result = remove_boilerplate(source)
    assert result.text == source
    assert result.removed == ()


def test_skips_abbreviations_and_preserves_work_authorization():
    requirement = "Applicants must work in the U.S. Work authorization is required."
    source = f"We are an equal opportunity employer. {requirement} Please apply online using the link below."
    result = remove_boilerplate(source)
    assert result.text == requirement
    assert len(result.removed) == 2


def test_cleanup_is_idempotent_and_leaves_unknown_wording_unchanged():
    source = "  Our people bring a unique perspective to the work we do.\r\nThank you for your interest in this role. "
    clean = remove_boilerplate(source)
    repeated = remove_boilerplate(clean.text)
    assert repeated.text == "Our people bring a unique perspective to the work we do."
    assert repeated.removed == ()


def test_synthetic_audit_tracks_missed_noise_and_protects_role_quotes():
    result = audit_cleaner()
    assert result["cases"] == 15
    assert result["removed_noise"] == 13 and result["missed_noise"] == 1
    assert result["kept_quotes"] == 19 and result["lost_quotes"] == 0
    assert result["false_removals"] == 0
    assert result["examples"][0]["id"] == "unseen-generic"
