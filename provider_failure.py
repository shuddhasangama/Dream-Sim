"""bgv-results (2 Dec): one structured line + one scrubbed Sentry event when a provider step
(background check, DigiLocker, live face) fails in our own code and is kept in its safe
"outcome unknown" state. Before this, those failures were swallowed with no log and no event.

What is sent: area, operation, internal request id, exception class, and for transport errors
the provider host and timeout. Never: personal data, provider bodies, tokens, exception text
(it can quote inputs), documents or images. Reporting itself never raises.
"""
import json
import logging

log = logging.getLogger('dhashu.provider')


def _sentry(tags, exc=None, message=None):
    try:
        import sentry_sdk
        with sentry_sdk.new_scope() as scope:
            for key, value in tags.items():
                if value is not None:
                    scope.set_tag(key, str(value)[:64])
            if exc is not None:
                # The exception TYPE only: its message may quote provider or member text.
                safe = type('ProviderStepFailed_' + type(exc).__name__, (Exception,), {})(
                    f"{tags.get('area')}.{tags.get('operation')} failed: {type(exc).__name__}")
                sentry_sdk.capture_exception(safe)
            else:
                sentry_sdk.capture_message(message or 'provider step failed', level='warning')
    except Exception:   # noqa: BLE001 - monitoring must never change the outcome
        pass


def step_failed(area, operation, exc, request_id=None, state='outcome_unknown'):
    """A local failure after (or around) a provider call. The caller keeps its safe state."""
    entry = {'event': 'provider_step_failed', 'area': area, 'operation': operation,
             'request_id': request_id, 'error_class': type(exc).__name__, 'state': state}
    try:
        log.error(json.dumps(entry, separators=(',', ':')))
    except Exception:   # noqa: BLE001
        pass
    _sentry({'area': area, 'operation': operation, 'request_id': request_id,
             'error_class': type(exc).__name__, 'state': state}, exc=exc)
    return entry


def transport_error(host, operation, exc, timeout):
    """The request may or may not have reached the provider (timeout / connection error)."""
    entry = {'event': 'provider_transport_error', 'host': host, 'operation': operation,
             'error_class': type(exc).__name__, 'timeout_seconds': timeout,
             'outcome': 'transport_error_outcome_unknown'}
    try:
        log.error(json.dumps(entry, separators=(',', ':')))
    except Exception:   # noqa: BLE001
        pass
    _sentry({'area': 'transport', 'operation': operation, 'host': host,
             'error_class': type(exc).__name__, 'timeout_seconds': timeout},
            message=f'provider transport error: {operation} {type(exc).__name__}')
    return entry
