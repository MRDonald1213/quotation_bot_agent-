"""Local recognition for photographed quotations."""
import platform
import shutil
import subprocess
from pathlib import Path

from ..domain.exceptions import DocumentParsingError
from .base import ParseResult

VISION = """
import Foundation
import Vision
let url = URL(fileURLWithPath: CommandLine.arguments[1])
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
try VNImageRequestHandler(url: url, options: [:]).perform([request])
let lines = (request.results ?? []).sorted { $0.boundingBox.midY > $1.boundingBox.midY }
var rows = [[VNRecognizedTextObservation]]()
for line in lines {
    if let previous = rows.last?.first,
       abs(previous.boundingBox.midY - line.boundingBox.midY) < min(previous.boundingBox.height, line.boundingBox.height) * 0.55 {
        rows[rows.count - 1].append(line)
    } else {
        rows.append([line])
    }
}
for row in rows {
    let parts = row.sorted { $0.boundingBox.minX < $1.boundingBox.minX }
                   .compactMap { $0.topCandidates(1).first?.string }
    print(parts.joined(separator: "  "))
}
"""


def parse_image(path: Path) -> ParseResult:
    if platform.system() == "Darwin" and shutil.which("swift"):
        command = ["swift", "-", str(path.resolve())]
    elif shutil.which("tesseract"):
        command = ["tesseract", str(path.resolve()), "stdout"]
    else:
        raise DocumentParsingError("Local image OCR requires macOS Vision with Swift or Tesseract.")
    try:
        result = subprocess.run(command, input=VISION if command[0] == "swift" else None,
                                capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DocumentParsingError("Local image OCR could not finish.") from exc
    if result.returncode or not result.stdout.strip():
        raise DocumentParsingError("No readable text in the photo. Check the original or upload a clearer copy.")
    return ParseResult(text=result.stdout.strip(), page_or_sheet_info="Image · local OCR")
