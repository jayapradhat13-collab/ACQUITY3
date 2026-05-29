import unittest

from app.security import RateLimiter, hash_password, token_digest, verify_password


class SecurityTests(unittest.TestCase):
    def test_password_hash_verification(self):
        salt, digest = hash_password("ChangeMe!123")
        self.assertTrue(verify_password("ChangeMe!123", salt, digest))
        self.assertFalse(verify_password("wrong-password", salt, digest))

    def test_token_digest_is_stable_and_not_plaintext(self):
        token = "sample-token"
        self.assertEqual(token_digest(token), token_digest(token))
        self.assertNotEqual(token_digest(token), token)

    def test_rate_limiter_blocks_after_limit(self):
        limiter = RateLimiter()
        self.assertTrue(limiter.allow("ip:login", 2, 60))
        self.assertTrue(limiter.allow("ip:login", 2, 60))
        self.assertFalse(limiter.allow("ip:login", 2, 60))


if __name__ == "__main__":
    unittest.main()
