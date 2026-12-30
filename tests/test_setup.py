"""Check local model installation handling with in-memory HTTP fixtures."""
import hashlib
import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from scripts.setup_models import download


class Response(io.BytesIO):
    status = 200
    url = "https://example.test/artifact"
    def __init__(self, data, start=0, total=None):
        super().__init__(data)
        self.headers={"Content-Length":str(total if total else len(data))}
        if start:
            self.status=206
            self.headers["Content-Range"]=f"bytes {start}-{start+len(data)-1}/{start+len(data)}"


class Downloads(unittest.TestCase):
    data=b"wishboard test data"
    sha=hashlib.sha256(data).hexdigest()

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file=Path(folder.name)/"model.gguf"
        self.partial=self.file.with_suffix(".gguf.partial")
        self.log=[]

    def fetch(self,check=False,stop=None):
        download(Response.url,self.file,self.sha,check,self.log.append,stop)

    @patch("urllib.request.urlopen")
    def test_missing_file_check_never_downloads(self,open_url):
        with self.assertRaises(FileNotFoundError):
            self.fetch(True)
        open_url.assert_not_called()
        self.assertFalse(self.partial.exists())

    @patch("urllib.request.urlopen")
    def test_resume_and_verify(self,open_url):
        self.partial.write_bytes(self.data[:5])
        open_url.return_value=Response(self.data[5:],5)
        self.fetch()
        self.assertEqual(open_url.call_args.args[0].get_header("Range"),"bytes=5-")
        self.assertEqual(self.file.read_bytes(),self.data)
        self.assertFalse(self.partial.exists())
        self.fetch(True)
        open_url.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_cancel_and_complete_partial(self,open_url):
        stop=threading.Event()
        stop.set()
        with self.assertRaisesRegex(RuntimeError,"停止"):
            self.fetch(stop=stop)
        self.partial.write_bytes(self.data)
        self.fetch()
        open_url.assert_not_called()
        self.assertEqual(self.file.read_bytes(),self.data)

    @patch("urllib.request.urlopen")
    def test_broken_transfer_not_installed(self,open_url):
        open_url.return_value=Response(self.data[:4],total=len(self.data))
        with self.assertRaisesRegex(RuntimeError,"中断"):
            self.fetch()
        self.assertFalse(self.file.exists())
        self.assertEqual(self.partial.read_bytes(),self.data[:4])
        open_url.return_value=Response(self.data[5:],5)
        with self.assertRaisesRegex(RuntimeError,"续传"):
            self.fetch()
        self.assertEqual(self.partial.read_bytes(),self.data[:4])

    @patch("urllib.request.urlopen")
    def test_mismatch_not_replaced(self,open_url):
        self.file.write_bytes(b"other weights")
        with self.assertRaisesRegex(RuntimeError,"校验失败"):
            self.fetch()
        open_url.assert_not_called()
        self.assertEqual(self.file.read_bytes(),b"other weights")
