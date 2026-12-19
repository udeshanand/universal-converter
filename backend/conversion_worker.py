import json
import sys
from pathlib import Path

from settings import load_settings


def _sanitize_error_message(msg: str, work_dir: Path) -> str:
    """Strip any filesystem paths from user-facing validation errors."""
    cleaned = msg.replace(str(work_dir), "<workspace>")
    return cleaned[:300]


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"ok": False, "status_code": 500, "code": "WORKER_ARGS", "message": "Invalid worker invocation."}))
        return 2

    manifest_path = Path(sys.argv[1])
    work_dir = manifest_path.parent
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        settings = load_settings()
        action = manifest["action"]

        if action == "convert":
            from converters.registry import convert_file
            inp = Path(manifest["input_paths"][0])
            out = Path(manifest["output_path"])
            target = manifest["target_ext"]
            options = manifest.get("options") or {}
            actual_out = convert_file(inp, target, out, options, settings)
        elif action == "merge_images_pdf":
            from converters.registry import convert_multiple_images_to_pdf
            inputs = [Path(p) for p in manifest["input_paths"]]
            out = Path(manifest["output_path"])
            options = manifest.get("options") or {}
            actual_out = convert_multiple_images_to_pdf(inputs, out, options, settings)
        elif action == "pdf_merge":
            from converters.document_converter import merge_pdfs
            inputs = [Path(p) for p in manifest["input_paths"]]
            out = Path(manifest["output_path"])
            actual_out = merge_pdfs(inputs, out, settings)
        elif action == "pdf_split":
            from converters.document_converter import split_pdf
            inp = Path(manifest["input_paths"][0])
            out = Path(manifest["output_path"])
            pages = manifest["pages"]
            actual_out = split_pdf(inp, pages, out, settings)
        elif action == "pdf_compress":
            from converters.document_converter import compress_pdf
            inp = Path(manifest["input_paths"][0])
            out = Path(manifest["output_path"])
            actual_out = compress_pdf(inp, out, settings)
        else:
            raise ValueError("Unknown worker action.")

        print(json.dumps({"ok": True, "output_path": str(actual_out)}))
        return 0

    except ValueError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "status_code": 400,
                    "code": "INVALID_CONVERSION_INPUT",
                    "message": _sanitize_error_message(str(exc), work_dir),
                }
            )
        )
        return 1
    except TimeoutError:
        print(
            json.dumps(
                {
                    "ok": False,
                    "status_code": 504,
                    "code": "JOB_TIMEOUT",
                    "message": "Conversion exceeded the allowed time limit.",
                }
            )
        )
        return 1
    except Exception:
        print(
            json.dumps(
                {
                    "ok": False,
                    "status_code": 422,
                    "code": "CONVERSION_FAILED",
                    "message": "The uploaded file could not be processed safely.",
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
