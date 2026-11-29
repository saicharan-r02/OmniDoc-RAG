"""OmniDoc-RAG command line entry point.

    python main.py                 start the API + web app (same as: python api.py)
    python main.py --mode ingest   index documents from PDF_Data into ChromaDB
    python main.py --mode test     run the unit tests
"""
import argparse
import os
import sys


def run_server(port: int = None):
    import uvicorn
    from api import app

    port = port or int(os.environ.get("PORT", 10000))
    print(f"Starting OmniDoc AI on http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


def run_ingestion(data_dir: str = "./PDF_Data", subject: str = None, rebuild: bool = False):
    """Run incremental or explicit safe rebuild ingestion into ChromaDB."""
    from src.ingestion.loader import process_directory_incrementally
    mode = "rebuild" if rebuild else "incremental"
    print(f"Starting {mode} ingestion from '{data_dir}'...")
    process_directory_incrementally(root_path=data_dir, subject_filter=subject, rebuild=rebuild)


def run_tests() -> int:
    import unittest
    suite = unittest.TestLoader().discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description="OmniDoc-RAG: Engineering Academic Assistant")
    parser.add_argument("--mode", choices=["serve", "app", "ingest", "test"], default="serve",
                        help="serve (default): API + web app, ingest: process documents, test: run unit tests")
    parser.add_argument("--port", type=int, help="Port for serve mode (default: $PORT or 10000)")
    parser.add_argument("--data-dir", default="./PDF_Data", help="Path to the document folder for ingestion")
    parser.add_argument("--subject", help="Only process this PDF_Data subject folder")
    parser.add_argument("--rebuild", action="store_true",
                        help="Clear matching vector records before ingestion; never deletes source files")
    args = parser.parse_args()

    if args.mode in ("serve", "app"):
        run_server(args.port)
    elif args.mode == "ingest":
        run_ingestion(args.data_dir, subject=args.subject, rebuild=args.rebuild)
    elif args.mode == "test":
        sys.exit(run_tests())


if __name__ == "__main__":
    main()
