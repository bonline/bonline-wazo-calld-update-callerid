import logging

from ari.exceptions import ARINotFound
from wazo_amid_client.exceptions import AmidProtocolError
from wazo_calld.plugins.applications.exceptions import NoSuchCall
from xivo.rest_api_helpers import APIException

from .exceptions import UpdateCallerIDError

logger = logging.getLogger(__name__)

# Asterisk's AMI Getvar/Setvar error when the channel has gone (main/manager.c)
AMI_NO_SUCH_CHANNEL = 'No such channel'


class UpdateCallerIDService:
    def __init__(self, ari, amid):
        self._ari = ari
        self._amid = amid

    def update_caller_id(self, call_id, request_data):
        """ Updates the CALLERID seen by the callee.
        Supports: overwrite, prepend, append

        The variable is read and written over AMI rather than ARI: ARI channel
        variable operations on a Stasis channel are queued on the channel's
        control queue behind any playback in progress, which blocks this
        request until the audio finishes.

        Raises NoSuchCall (404) if the call has ended, including when the
        channel hangs up between the ARI lookup and the AMI actions, and
        UpdateCallerIDError (500) for anything else.
        """
        new_text = request_data["caller_id"]
        mode = request_data["mode"]

        try:
            channel_name = self._get_channel_name(call_id)

            if mode == "overwrite":
                final_name = new_text
            else:
                current_name = self._get_caller_id_name(call_id, channel_name)

                if mode == "prepend":
                    final_name = f"{new_text}{current_name}"
                elif mode == "append":
                    final_name = f"{current_name}{new_text}"
                else:
                    final_name = new_text

            self._ami_action(call_id, 'Setvar', {
                'Channel': channel_name,
                'Variable': 'CALLERID(name)',
                'Value': final_name,
            })

            return {}, 204

        except APIException:
            raise
        except Exception as e:
            logger.exception('Failed to update caller ID of call %s', call_id)
            raise UpdateCallerIDError(call_id, _describe(e))

    def _get_channel_name(self, call_id):
        # Snapshot read from the Stasis cache; does not queue on the channel
        try:
            return self._ari.channels.get(channelId=call_id).json['name']
        except ARINotFound:
            raise NoSuchCall(call_id)

    def _get_caller_id_name(self, call_id, channel_name):
        response = self._ami_action(call_id, 'Getvar', {
            'Channel': channel_name,
            'Variable': 'CALLERID(name)',
        })
        for message in response:
            if 'Value' in message:
                return message['Value']
        return ''

    def _ami_action(self, call_id, action, params):
        try:
            return self._amid.action(action, params)
        except AmidProtocolError as e:
            if e.message == AMI_NO_SUCH_CHANNEL:
                raise NoSuchCall(call_id)
            raise


def _describe(error):
    """A non-empty description of an exception.

    ari-py's exceptions don't pass a message to Exception.__init__, so their
    str() is empty; use the ARI response's message or the underlying error.
    """
    for detail in (
        str(error),
        getattr(error, 'original_message', None),
        getattr(error, 'original_error', None),
    ):
        if detail:
            return f'{type(error).__name__}: {detail}'
    return repr(error)
