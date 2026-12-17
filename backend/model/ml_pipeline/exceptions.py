class PipelineError(Exception):
    """Base class for all errors in the ML pipeline."""
    pass


class DataFileNotFoundError(PipelineError):
    """Raised when the data file does not exist."""
    pass


class DataValidationError(PipelineError):
    """Raised when loaded data does not look as expected."""
    pass

class DataSaveError(PipelineError):
    """Raised when the prepared data cannot be saved."""
    pass