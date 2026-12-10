"""A robust, production-quality source code metrics and checksum analyzer.

This utility calculates source lines of code (SLOC), comment counts, blank lines,
and cryptographic checksums across single files or entire directory trees.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class LanguageSpec:
    """Defines syntax patterns for code counting."""

    name: str
    single_line_comments: Tuple[str, ...] = ()
    multi_line_starts: Tuple[str, ...] = ()
    multi_line_ends: Tuple[str, ...] = ()


# Mapping of file extensions to their language syntax specifications
LANGUAGE_DEFINITIONS: Dict[str, LanguageSpec] = {
    ".py": LanguageSpec("Python", ("#",), ("\"\"\"", "'''"), ("\"\"\"", "'''")),
    ".js": LanguageSpec("JavaScript", ("//",), ("/*",), ("*/",)),
    ".ts": LanguageSpec("TypeScript", ("//",), ("/*",), ("*/",)),
    ".jsx": LanguageSpec("JavaScript React", ("//",), ("/*",), ("*/",)),
    ".tsx": LanguageSpec("TypeScript React", ("//",), ("/*",), ("*/",)),
    ".c": LanguageSpec("C", ("//",), ("/*",), ("*/",)),
    ".h": LanguageSpec("C Header", ("//",), ("/*",), ("*/",)),
    ".cpp": LanguageSpec("C++", ("//",), ("/*",), ("*/",)),
    ".hpp": LanguageSpec("C++ Header", ("//",), ("/*",), ("*/",)),
    ".rs": LanguageSpec("Rust", ("//",), ("/*",), ("*/",)),
    ".go": LanguageSpec("Go", ("//",), ("/*",), ("*/",)),
    ".java": LanguageSpec("Java", ("//",), ("/*",), ("*/",)),
    ".rb": LanguageSpec("Ruby", ("#",), ("=begin",), ("=end",)),
    ".sh": LanguageSpec("Shell", ("#",)),
    ".sql": LanguageSpec("SQL", ("--",), ("/*",), ("*/",)),
    ".html": LanguageSpec("HTML", (), ("<!--",), ("-->",)),
    ".css": LanguageSpec("CSS", (), ("/*",), ("*/",)),
}


@dataclass
class FileMetrics:
    """Metrics captured for an individual file."""

    file_path: str
    language: str
    total_lines: int = 0
    code_lines: int = 0
    comment_lines: int = 0
    blank_lines: int = 0
    size_bytes: int = 0
    sha256: str = ""


@dataclass
class SummaryReport:
    """Aggregated metrics across all analyzed files."""

    total_files: int = 0
    total_lines: int = 0
    code_lines: int = 0
    comment_lines: int = 0
    blank_lines: int = 0
    total_bytes: int = 0
    by_language: Dict[str, Dict[str, int]] = field(default_factory=dict)
    files: List[FileMetrics] = field(default_factory=list)


class CodeAnalyzer:
    """Performs code line breakdown and checksum calculations."""

    def __init__(self, buffer_size: int = 65536) -> None:
        self.buffer_size = buffer_size

    def compute_sha256(self, path: Path) -> str:
        """Compute the SHA-256 hash of a file efficiently."""
        hasher = hashlib.sha256()
        with path.open("rb") as file_handle:
            while chunk := file_handle.read(self.buffer_size):
                hasher.update(chunk)
        return hasher.hexdigest()

    def analyze_file(self, path: Path) -> Optional[FileMetrics]:
        """Analyze line types and checksum for a single source file."""
        extension = path.suffix.lower()
        spec = LANGUAGE_DEFINITIONS.get(extension)
        language = spec.name if spec else "Unknown / Plain Text"

        try:
            content = path.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()
        except OSError:
            return None

        total_lines = len(lines)
        blank_lines = 0
        comment_lines = 0
        code_lines = 0
        in_multiline = False
        active_delimiter = ""

        for line in lines:
            stripped = line.strip()
            if not stripped:
                blank_lines += 1
                continue

            if in_multiline:
                comment_lines += 1
                if active_delimiter and active_delimiter in stripped:
                    in_multiline = False
                    active_delimiter = ""
                continue

            # Check if line initiates a multi-line comment block
            started_multi = False
            if spec:
                for start, end in zip(spec.multi_line_starts, spec.multi_line_ends):
                    if stripped.startswith(start):
                        comment_lines += 1
                        if not (start != end and end in stripped[len(start):]):
                            in_multiline = True
                            active_delimiter = end
                        started_multi = True
                        break

            if started_multi:
                continue

            # Check single line comments
            if spec and any(stripped.startswith(pre) for pre in spec.single_line_comments):
                comment_lines += 1
            else:
                code_lines += 1

        return FileMetrics(
            file_path=str(path),
            language=language,
            total_lines=total_lines,
            code_lines=code_lines,
            comment_lines=comment_lines,
            blank_lines=blank_lines,
            size_bytes=path.stat().st_size,
            sha256=self.compute_sha256(path),
        )

    def process_paths(
        self,
        target_paths: Sequence[Path],
        ignore_dirs: Optional[Sequence[str]] = None,
    ) -> SummaryReport:
        """Walk target directories or files and produce an aggregated summary report."""
        ignored = set(ignore_dirs or (".git", ".venv", "node_modules", "__pycache__", ".idea", ".vscode"))
        report = SummaryReport()

        for target in target_paths:
            if target.is_file():
                metrics = self.analyze_file(target)
                if metrics:
                    self._aggregate_metrics(report, metrics)
            elif target.is_dir():
                for root, dirs, files in os.walk(target):
                    dirs[:] = [d for d in dirs if d not in ignored]
                    for file_name in files:
                        file_path = Path(root) / file_name
                        metrics = self.analyze_file(file_path)
                        if metrics:
                            self._aggregate_metrics(report, metrics)

        return report

    @staticmethod
    def _aggregate_metrics(report: SummaryReport, metrics: FileMetrics) -> None:
        """Helper to accumulate file metrics into the report aggregation."""
        report.files.append(metrics)
        report.total_files += 1
        report.total_lines += metrics.total_lines
        report.code_lines += metrics.code_lines
        report.comment_lines += metrics.comment_lines
        report.blank_lines += metrics.blank_lines
        report.total_bytes += metrics.size_bytes

        lang = metrics.language
        if lang not in report.by_language:
            report.by_language[lang] = {"files": 0, "code": 0, "comments": 0, "blanks": 0, "lines": 0}
        report.by_language[lang]["files"] += 1
        report.by_language[lang]["code"] += metrics.code_lines
        report.by_language[lang]["comments"] += metrics.comment_lines
        report.by_language[lang]["blanks"] += metrics.blank_lines
        report.by_language[lang]["lines"] += metrics.total_lines


def display_report_table(report: SummaryReport) -> None:
    """Print a formatted terminal table representing summary counts."""
    print("=" * 78)
    print(f"{'Language':<22} {'Files':>8} {'Lines':>10} {'Code':>10} {'Comments':>10} {'Blanks':>10}")
    print("-" * 78)
    for lang, counts in sorted(report.by_language.items(), key=lambda x: x[1]["code"], reverse=True):
        print(
            f"{lang:<22} {counts['files']:>8} {counts['lines']:>10} "
            f"{counts['code']:>10} {counts['comments']:>10} {counts['blanks']:>10}"
        )
    print("=" * 78)
    print(
        f"{'Total':<22} {report.total_files:>8} {report.total_lines:>10} "
        f"{report.code_lines:>10} {report.comment_lines:>10} {report.blank_lines:>10}"
    )
    print("=" * 78)
    print(f"Total Payload Size: {report.total_bytes / 1024:.2f} KB\n")


def main() -> int:
    """Command-line interface entry point."""
    parser = argparse.ArgumentParser(
        description="Sum and analyze source code lines, comments, and checksums."
    )
    parser.add_argument(
        "paths",
        metavar="PATH",
        type=Path,
        nargs="*",
        default=[Path(".")],
        help="File or directory paths to analyze (default: current directory)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output metrics in JSON format instead of table",
    )
    args = parser.parse_args()

    analyzer = CodeAnalyzer()
    report = analyzer.process_paths(args.paths)

    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        display_report_table(report)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
