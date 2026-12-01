"""WS53 SDK Linux signer outputs for a 1024-byte, deterministic test payload."""
import importlib.util
from pathlib import Path
from hashlib import sha256
import unittest

SRC = Path(__file__).resolve().parents[2] / "src"
CFG = SRC / "build/config/target_config/ws53/sign_config"
spec = importlib.util.spec_from_file_location("signer", SRC / "tools/bin/sign_tool/sign_tool_native.py")
signer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signer)

REFERENCE = {
    "flashboot_ws53_ecc": "e96a5ba519f7ccdf12e78ae776d65c344f05b7981ba9e500ffe33ad88e1692a9",
    "param_bin_ecc": "68ac7a77a69ecf735ea9ac21e1ffb462bdbbbbe4af7fea8fadfb518e31ca76ba",
    "ssb_ws53_ecc": "e96a5ba519f7ccdf12e78ae776d65c344f05b7981ba9e500ffe33ad88e1692a9",
    "ws53_liteos_app_ecc": "78cabfc07217814d0bf6e33900ed15c9479b93ae9016d85556031dc1f12d8cd3",
}


class SignerTest(unittest.TestCase):
    def test_official_ws53_digest_images(self):
        body = bytes(range(256)) * 4
        for name, digest in REFERENCE.items():
            with self.subTest(config=name):
                config = signer.load_config(CFG / (name + ".cfg"))
                self.assertEqual(sha256(signer.pack_firmware(config, body)).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
