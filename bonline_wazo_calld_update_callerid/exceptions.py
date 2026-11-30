from xivo.rest_api_helpers import APIException


class NoSuchCall(APIException):
    """The call has ended: same body as wazo-calld's own NoSuchCall."""

    def __init__(self, call_id):
        super().__init__(
            status_code=404,
            message='No such call',
            error_id='no-such-call',
            details={'call_id': call_id},
        )


class UpdateCallerIDError(APIException):
    def __init__(self, call_id, error):
        super().__init__(
            status_code=500,
            message=f'Failed to update caller ID: {error}',
            error_id='update-caller-id-error',
            details={'call_id': call_id, 'error': error},
        )
