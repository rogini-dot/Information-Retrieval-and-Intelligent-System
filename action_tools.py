import os
import sys
import subprocess
import tempfile
from datetime import datetime
import openpyxl
from fpdf import FPDF

OUTPUT_DIR = "generated_files"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def generate_file(file_type: str, data: dict, filename: str = None) -> dict:
    """
    file_type: 'xlsx' or 'pdf'
    data: structured content, e.g. {"headers": [...], "rows": [[...], [...]]}
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = filename or f"output_{timestamp}"
    filepath = os.path.join(OUTPUT_DIR, f"{filename}.{file_type}")

    try:
        if file_type == "xlsx":
            wb = openpyxl.Workbook()
            ws = wb.active
            if "headers" in data:
                ws.append(data["headers"])
            for row in data.get("rows", []):
                ws.append(row)
            wb.save(filepath)

        elif file_type == "pdf":
            pdf = FPDF()
            pdf.add_page()
            pdf.set_font("Arial", size=12)
            for line in data.get("text_lines", []):
                pdf.multi_cell(0, 10, line)
            pdf.output(filepath)

        else:
            return {"success": False, "error": f"Unsupported file_type: {file_type}"}

        return {"success": True, "filepath": filepath}

    except Exception as e:
        return {"success": False, "error": str(e)}


def execute_code(code: str, timeout: int = 10) -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        script_path = os.path.join(tmpdir, "script.py")
        with open(script_path, "w") as f:
            f.write(code)

        try:
            result = subprocess.run(
                [sys.executable, script_path],
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=os.environ.copy()
            )
            return {
                "success": result.returncode == 0,
                "stdout": result.stdout[:2000],
                "stderr": result.stderr[:2000]
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"Execution exceeded {timeout}s timeout"}
        except Exception as e:
            return {"success": False, "error": str(e)}