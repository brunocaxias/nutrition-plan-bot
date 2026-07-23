class AiCompletionError(RuntimeError):
    pass


class AiAuthenticationError(AiCompletionError):
    pass


class AiTransientError(AiCompletionError):
    pass


class AiTruncatedResponseError(AiCompletionError):
    pass


class AiResponseFormatError(AiCompletionError):
    pass
