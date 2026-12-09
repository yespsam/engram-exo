from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.photo_tabletop_score import read_rosters


class PhotoRosterTest(unittest.TestCase):
    def test_disjoint_sources_and_receipt(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for offset, batch in enumerate(("initial", "replication")):
                folder = root/batch
                folder.mkdir()
                rows = []
                for i in range(192):
                    tag = str(offset*192+i)
                    x = 12 if i%2 == 0 else 35
                    rows.append(dict(id=int(tag), flickr=f"https://example.org/{tag}_s.jpg", x=x,
                                     size=[48,16], box=[x-1,1,2,2], jpeg_sha256=tag, gray_sha256=tag))
                raw = "\n".join(map(json.dumps,rows)).encode()
                (folder/"sources.jsonl").write_bytes(raw)
                (folder/"source-receipt.json").write_text(json.dumps(dict(sources_sha256=sha256(raw).hexdigest())))
            self.assertEqual(len(read_rosters(root)["initial"]), 192)
            rows[0]["flickr"] = "https://example.org/0_another_size.jpg"
            raw = "\n".join(map(json.dumps,rows)).encode()
            (folder/"sources.jsonl").write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"hash"):
                read_rosters(root)
            (folder/"source-receipt.json").write_text(json.dumps(dict(sources_sha256=sha256(raw).hexdigest())))
            with self.assertRaisesRegex(ValueError,"repeated"):
                read_rosters(root)
