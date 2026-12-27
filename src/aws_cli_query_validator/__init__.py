"""Checks the --query part of AWS CLI commands in scripts, offline and without an AWS account."""

from aws_cli_query_validator.check import Finding, Report, Skipped, check_query, check_script

__all__ = ["Finding", "Report", "Skipped", "check_query", "check_script"]
