"""Open one reviewed deck in a local editor with direct PPTX and PDF downloads."""

import argparse
from binascii import Error as Base64Error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from secrets import token_urlsafe
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import BadZipFile

from jsonschema import ValidationError
from PIL import Image

from check_manuscript_copy import add_arguments as add_copy_arguments
from make_deck import make, require


MAX_REQUEST = 64 * 1024**2
FORMATS = {
    "/export/pptx": ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "/export/pdf": ("pdf", "application/pdf"),
}
EXPORT_ERRORS = (ValueError, TypeError, KeyError, OSError, BadZipFile, Base64Error,
                 Image.DecompressionBombError, ValidationError)


def serve(args):
    token = token_urlsafe(24)
    name = re.sub(r"[^\w .-]", "_", args.name or args.manuscript.stem).strip(". ")[:100] or "deck"
    with TemporaryDirectory() as temporary:
        stage = Path(temporary) / "preview"
        stage.mkdir()
        preview_args = argparse.Namespace(**{**vars(args), "html_only": True})
        require(make(preview_args, stage, export_token=token), "文稿含未匹配页面，请先审阅制作报告。")
        editor = (stage / "deck.html").read_bytes()
        legacy_edits = (stage / "edits.json").read_bytes() if args.legacy_review_sha256 else None

    class EditorRequest(BaseHTTPRequestHandler):
        def respond(self, status, data, mime, filename=None, delivery=None):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if delivery:
                self.send_header("X-Deck-Delivery-Status", delivery)
            if filename:
                self.send_header("Content-Disposition", "attachment; filename=\"deck." + filename
                                 + "\"; filename*=UTF-8''" + quote(f"{name}.{filename}", safe=""))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def error(self, status, message):
            self.respond(status, json.dumps({"error": message}, ensure_ascii=False).encode(),
                         "application/json; charset=utf-8")

        @property
        def address(self):
            return f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != self.address:
                self.error(404, "找不到该页面。")
                return
            self.respond(200, editor, "text/html; charset=utf-8")

        def do_POST(self):
            if (self.headers.get("Host") != self.address
                    or self.headers.get("Origin") != f"http://{self.address}"
                    or self.headers.get("X-Deck-Session") != token):
                self.error(403, "请从当前编辑页发起导出。")
                return
            if self.path not in FORMATS:
                self.error(404, "不支持此导出格式。")
                return
            extension, mime = FORMATS[self.path]
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = 0
            if self.headers.get_content_type() != "application/json" or not 0 < size <= MAX_REQUEST:
                self.error(400, "修改文件为空、格式不正确或超过 64 MB。")
                return
            try:
                self.connection.settimeout(30)
                data = self.rfile.read(size)
                require(len(data) == size, "修改传输不完整，请重试。")
                with TemporaryDirectory() as temporary:
                    folder = Path(temporary)
                    edits = folder / "edits.json"
                    edits.write_bytes(data)
                    initial_edits = None
                    if legacy_edits is not None:
                        initial_edits = folder / "initial-edits.json"
                        initial_edits.write_bytes(legacy_edits)
                    stage = folder / "export"
                    stage.mkdir()
                    request_args = argparse.Namespace(**{**vars(args), "edits": edits, "html_only": extension == "pdf"})
                    if not make(request_args, stage, initial_edits=initial_edits):
                        report_file = stage / "make-report.json"
                        if report_file.exists():
                            report = json.loads(report_file.read_text(encoding="utf-8"))
                            if report["copy_verification"]["status"] == "rejected":
                                raise ValueError("导出文案检查未通过，请核对原文、文案映射和本次编辑。")
                            raise ValueError("导出字体声明未通过，请核对字体替换记录。")
                        raise ValueError("文稿含未匹配页面，请先审阅制作报告。")
                    copy_status = json.loads((stage / "copy-report.json").read_text(encoding="utf-8"))["status"]
                    result = stage / f"deck.{extension}"
                    if extension == "pptx":
                        subprocess.run([args.node, str(Path(__file__).with_name("audit_replay.cjs")),
                                        str(stage / "replay.html")],
                                       check=True, capture_output=True, text=True, timeout=90)
                    if extension == "pdf":
                        subprocess.run([args.node, str(Path(__file__).with_name("export_pdf.cjs")),
                                        str(stage / "replay.html"), str(result)],
                                       check=True, capture_output=True, text=True, timeout=90)
                    exported = result.read_bytes()
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as error:
                if isinstance(error, subprocess.CalledProcessError) and error.returncode == 2:
                    detail = error.stderr.strip()
                    if not detail:
                        try:
                            report = json.loads(error.stdout)
                            issues = [issue for check in report.get("checks", []) for issue in check.get("issues", [])]
                            detail = " / ".join(dict.fromkeys(issues))
                        except (ValueError, TypeError, AttributeError):
                            pass
                    self.error(422, "导出排版未通过，请在编辑页调整：" + (detail[:2000] or "请运行浏览器复验查看具体页码。"))
                    return
                print(getattr(error, "stderr", None) or str(error), file=sys.stderr)
                self.error(500, "导出暂时失败，修改仍在编辑页。请确认本机 Node.js、Chromium 和 Playwright 可用。")
                return
            except EXPORT_ERRORS as error:
                message = str(error)
                if "Native PPTX does not support curve" in message:
                    message = "此稿含原生 PPTX 暂不支持的曲线，可以导出 PDF。"
                self.error(422, message)
                return
            delivery = "copy_checked" if extension == "pptx" and copy_status == "passed" else "draft"
            self.respond(200, exported, mime, extension, delivery)

    with ThreadingHTTPServer(("127.0.0.1", args.port), EditorRequest) as server:
        print(f"打开编辑稿  http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


def main():
    from check_style_selection import add_selection_arguments
    parser = argparse.ArgumentParser(description=__doc__)
    add_selection_arguments(parser)
    add_copy_arguments(parser)
    parser.add_argument("pack", type=Path, help="Reviewed design pack directory or ZIP")
    parser.add_argument("manuscript", type=Path, help="Confirmed semantic manuscript")
    parser.add_argument("--assets", type=Path, help="Replaceable content assets")
    parser.add_argument("--source", type=Path, help="Verify source and artwork")
    parser.add_argument("--inheritance-review", type=Path, help="Check reviewed layers against the source pack")
    parser.add_argument("--edits", type=Path, help="Initial edits saved from the editor")
    parser.add_argument("--port", type=int, default=8769, help="Local editor port")
    parser.add_argument("--name", help="Download filename without extension")
    parser.add_argument("--node", default="node", help="Node.js executable for PPTX/PDF export")
    args = parser.parse_args()
    try:
        serve(args)
    except KeyboardInterrupt:
        return
    except EXPORT_ERRORS as error:
        parser.exit(2, f"无法启动编辑页：{error}\n")


if __name__ == "__main__":
    main()
