import unittest

from src.ui_protocol import menu_actions


class MenuActionsTests(unittest.TestCase):
    def test_default_multi_character(self):
        state = {
            "characters": {"a": {"status": "idle"}, "b": {"status": "idle"}},
            "target": "a",
            "detached": set(),
            "chatting": False,
        }
        self.assertEqual(
            menu_actions(state),
            ["group_chat", "text_input", "agent", "zoom_in", "zoom_out", "detach", "settings", "toggle_awareness", "quit"],
        )

    def test_single_character_has_no_detach(self):
        state = {"characters": {"a": {"status": "idle"}}, "target": "a"}
        self.assertNotIn("detach", menu_actions(state))
        self.assertNotIn("attach", menu_actions(state))

    def test_chatting_first_item_is_stop_chat(self):
        state = {
            "characters": {"a": {"status": "idle"}, "b": {"status": "idle"}},
            "target": "a",
            "chatting": True,
        }
        self.assertEqual(menu_actions(state)[0], "stop_chat")

    def test_detached_target_shows_attach(self):
        state = {
            "characters": {"a": {"status": "idle"}, "b": {"status": "idle"}},
            "target": "a",
            "detached": {"a"},
        }
        actions = menu_actions(state)
        self.assertIn("attach", actions)
        self.assertNotIn("detach", actions)

    def test_busy_status_turns_text_input_into_interrupt(self):
        for status in ("thinking", "speaking", "working"):
            state = {"characters": {"a": {"status": status}}, "target": "a"}
            actions = menu_actions(state)
            self.assertIn("interrupt", actions, status)
            self.assertNotIn("text_input", actions, status)


if __name__ == "__main__":
    unittest.main()
