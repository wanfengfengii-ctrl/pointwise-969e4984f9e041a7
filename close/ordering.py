from common import Problem


def order_by_capture(recordings):
    ordered = sorted(recordings, key=lambda origin: origin.capture_order)
    orders = [origin.capture_order for origin in ordered]
    if orders != list(range(1, len(ordered) + 1)):
        raise Problem('invalid_recording_order')
    if len({origin.piece_id for origin in ordered}) != len(ordered):
        raise Problem('invalid_recording_order')
    return ordered
