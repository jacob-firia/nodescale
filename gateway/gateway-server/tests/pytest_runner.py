#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Pytest runner for IoT Gateway tests with selective execution.

Usage:
    python pytest_runner.py              # Run all tests
    python pytest_runner.py --unit       # Run only unit tests
    python pytest_runner.py --integration # Run only integration tests
    python pytest_runner.py --e2e        # Run only e2e tests
"""

import argparse
import sys

import pytest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run IoT Gateway tests")
    parser.add_argument("--unit", action="store_true", help="Run unit tests only")
    parser.add_argument("--integration", action="store_true", help="Run integration tests only")
    parser.add_argument("--e2e", action="store_true", help="Run e2e tests only")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--coverage", action="store_true", help="Run with coverage")

    args = parser.parse_args()

    pytest_args = []

    # Determine which tests to run
    if args.unit:
        pytest_args.append("tests/unit/")
    elif args.integration:
        pytest_args.append("tests/integration/")
    elif args.e2e:
        pytest_args.append("tests/e2e/")
    else:
        pytest_args.extend(["tests/unit/", "tests/integration/", "tests/e2e/"])

    # Add verbosity
    if args.verbose:
        pytest_args.append("-v")

    # Add coverage
    if args.coverage:
        pytest_args.extend(["--cov=.", "--cov-report=term-missing"])

    # Run pytest
    exit_code = pytest.main(pytest_args)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
