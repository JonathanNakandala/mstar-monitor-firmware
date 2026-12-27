"""Golden snapshots: the extra lint rules on every image, and the rule list."""

import pytest

from test_golden import each, run

pytestmark = pytest.mark.golden


def test_check_extra_rules(golden, tmp_path):
    each(golden, tmp_path, "check-extra", lambda label, p: ["check", p, "--select", "extra"])


def test_check_list_rules(golden):
    golden.compare("check-list-rules/list", run(["check", "--list-rules"]))
    golden.assert_ok()
