"""Which models each agent offers, taken from the agents themselves."""

import json
import os
import unittest
from unittest import mock

from fakes import Sandbox, agents, env


class ParseTest(unittest.TestCase):
    def test_agy_list_without_spinner_and_header(self):
        raw = ("\r\x1b[2KFetching available models...\rMODEL    DESCRIPTION\n"
               "gemini-4-carbon-medium\tGemini Carbon (Medium)\ngemini-4-neon-low      Gemini Neon (Low)\n")
        self.assertEqual(agents._parse_agy_models(raw), ["gemini-4-carbon-medium", "gemini-4-neon-low"])

    def test_pi_list_becomes_provider_and_model(self):
        raw = ("a note from an extension\nprovider       model            context  max-out\n"
               "antigravity    gemini-4-neon    1.0M     262.1K\nopenrouter     acme/big:free    1M       128K\n")
        self.assertEqual(agents._parse_pi_models(raw), ["antigravity/gemini-4-neon", "openrouter/acme/big:free"])
        self.assertEqual(agents._parse_pi_models("No models available. Log in first."), [])


class CapabilitiesTest(Sandbox):
    def test_every_listed_model_can_be_used_in_a_team(self):
        code, out, _ = self.swarm("capabilities")
        self.assertEqual(code, 0)
        listed = [line.strip() for line in out.splitlines() if line.startswith("  ")]
        self.assertEqual(listed, ["claude:sonnet", "claude:opus", "claude:haiku", "pi:acme/small-1", "agy:big-2-high"])
        for spec in listed:
            self.assertEqual(env.parse_team(f"{spec},{spec}")[1]["model"], spec.partition(":")[2])

    def test_json_for_other_tools_and_one_agent_alone(self):
        found = json.loads(self.swarm("capabilities", "pi", "--json")[1])
        self.assertEqual(found, {"schema_version": 1, "agents": {
            "pi": {"models": ["acme/small-1"], "source": "live", "error": None}}})

    def test_an_agent_that_cannot_list_is_named_and_the_others_still_show(self):
        with mock.patch.dict(os.environ, {"FAKE_DIE": "pi"}):
            code, out, _ = self.swarm("capabilities")
        self.assertEqual(code, 0)
        self.assertIn("pi: no list (not logged in)", out)
        self.assertIn("agy:big-2-high", out)


if __name__ == "__main__":
    unittest.main()
