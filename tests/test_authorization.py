import unittest

from core.authorization import AuthorizationError, SectionAuthorizer


class SectionAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.authorizer = SectionAuthorizer("a sufficiently long local secret")

    def test_ticket_is_bound_to_session_scope_and_expiry(self):
        ticket = self.authorizer.issue("session-1", ("write_file", "run_terminal"), ttl_seconds=10, now=100)
        self.assertTrue(self.authorizer.verify(ticket, "session-1", "write_file", now=110))
        self.assertFalse(self.authorizer.verify(ticket, "session-2", "write_file", now=110))
        self.assertFalse(self.authorizer.verify(ticket, "session-1", "read_file", now=110))
        self.assertFalse(self.authorizer.verify(ticket, "session-1", "write_file", now=111))

    def test_tampering_and_short_secret_fail(self):
        with self.assertRaises(AuthorizationError):
            SectionAuthorizer("short")
        ticket = self.authorizer.issue("session-1", ("write_file",), now=100)
        altered = ticket[:-1] + ("0" if ticket[-1] != "0" else "1")
        self.assertFalse(self.authorizer.verify(altered, "session-1", "write_file", now=100))


if __name__ == "__main__":
    unittest.main()
