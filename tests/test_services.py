import logging
from unittest.mock import Mock

import pytest
import requests
from ari.exceptions import ARINotFound, ARIServerError
from wazo_amid_client.exceptions import AmidProtocolError
from wazo_calld.plugins.applications.exceptions import NoSuchCall

from bonline_wazo_calld_update_callerid.exceptions import UpdateCallerIDError
from bonline_wazo_calld_update_callerid.services import UpdateCallerIDService

CALL_ID = '1700000000.123'
CHANNEL_NAME = 'PJSIP/trunk-00000001'


def http_error(status_code, body):
    response = requests.Response()
    response.status_code = status_code
    response._content = body.encode()
    return requests.HTTPError(response=response)


def ami_error(message):
    response = requests.Response()
    response.status_code = 200
    response._content = f'[{{"Response": "Error", "Message": "{message}"}}]'.encode()
    return AmidProtocolError(response)


def make_service(ari_error=None, amid=None):
    ari = Mock()
    if ari_error:
        ari.channels.get.side_effect = ari_error
    else:
        ari.channels.get.return_value.json = {'name': CHANNEL_NAME}
    if amid is None:
        amid = Mock(action=Mock(return_value=[{'Response': 'Success', 'Value': 'Bob'}]))
    return UpdateCallerIDService(ari, amid), amid


@pytest.mark.parametrize('mode,expected', [
    ('prepend', 'Sales: Bob'),
    ('append', 'BobSales: '),
    ('overwrite', 'Sales: '),
])
def test_update_caller_id(mode, expected):
    service, amid = make_service()

    result = service.update_caller_id(CALL_ID, {'caller_id': 'Sales: ', 'mode': mode})

    assert result == ({}, 204)
    amid.action.assert_called_with('Setvar', {
        'Channel': CHANNEL_NAME,
        'Variable': 'CALLERID(name)',
        'Value': expected,
    })


def test_channel_not_found_in_ari_is_no_such_call():
    error = ARINotFound(Mock(), http_error(404, '{"message": "Channel not found"}'))
    assert str(error) == ''  # why the old 500 body was {"error": ""}
    service, _ = make_service(ari_error=error)

    with pytest.raises(NoSuchCall) as raised:
        service.update_caller_id(CALL_ID, {'caller_id': 'x', 'mode': 'overwrite'})

    assert raised.value.status_code == 404
    assert raised.value.id_ == 'no-such-call'
    assert raised.value.details == {'call_id': CALL_ID}


@pytest.mark.parametrize('mode,failing_action', [
    ('prepend', 'Getvar'),
    ('overwrite', 'Setvar'),
])
def test_hangup_before_ami_action_is_no_such_call(mode, failing_action):
    amid = Mock(action=Mock(side_effect=ami_error('No such channel')))
    service, _ = make_service(amid=amid)

    with pytest.raises(NoSuchCall):
        service.update_caller_id(CALL_ID, {'caller_id': 'x', 'mode': mode})

    assert amid.action.call_args.args[0] == failing_action


def test_other_ami_error_is_500_and_logged(caplog):
    amid = Mock(action=Mock(side_effect=ami_error('Variable not set')))
    service, _ = make_service(amid=amid)

    with caplog.at_level(logging.ERROR), pytest.raises(UpdateCallerIDError) as raised:
        service.update_caller_id(CALL_ID, {'caller_id': 'x', 'mode': 'overwrite'})

    assert raised.value.status_code == 500
    assert raised.value.id_ == 'update-caller-id-error'
    assert 'Variable not set' in raised.value.message
    assert caplog.records[0].exc_info is not None


def test_ari_error_with_empty_str_uses_ari_message():
    error = ARIServerError(Mock(), http_error(500, '{"message": "Internal Server Error"}'))
    service, _ = make_service(ari_error=error)

    with pytest.raises(UpdateCallerIDError) as raised:
        service.update_caller_id(CALL_ID, {'caller_id': 'x', 'mode': 'overwrite'})

    assert raised.value.details['error'] == 'ARIServerError: Internal Server Error'


def test_error_without_any_message_falls_back_to_repr():
    service, _ = make_service(ari_error=KeyError())

    with pytest.raises(UpdateCallerIDError) as raised:
        service.update_caller_id(CALL_ID, {'caller_id': 'x', 'mode': 'overwrite'})

    assert raised.value.details['error'] == 'KeyError()'
