"""Shared diagnostics for the parent and worker."""


def diagnostic(code, stage, message, **context):
    return dict(code=code, stage=stage, message=message, context=context)


class Failure(Exception):
    def __init__(self, status, code, stage, message, **context):
        super().__init__(message)
        self.status = status
        self.error = diagnostic(code, stage, message, **context)
        self.warnings = []
