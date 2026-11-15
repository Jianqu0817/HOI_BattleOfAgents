"""Normal country selection for explicit proposal fixtures; never retries or posts orders."""

def build_player_target(game, initial, target, build, *, request_prefix):
    """Select only for proposal construction; restore before any execution starts."""
    initial_state=game.country_status(initial,request_id=request_prefix+'.before')['state']
    target_state=(initial_state if target==initial else game.country_status(target,request_id=request_prefix+'.target')['state'])
    if (initial_state.get('paused')is not True or target_state.get('paused')is not True
            or initial_state['played_index']!=initial_state['country_index']):
        raise RuntimeError('capture initial country is not the paused played country')
    try:
        if target!=initial:game.control(initial,target,request_id=request_prefix+'.select')
        return build()
    finally:
        # A lost switch/build receipt is not retried. Re-read current control before restoration.
        current=game.country_status(initial,request_id=request_prefix+'.restore_read')['state']
        if current['played_index']!=initial_state['country_index']:
            if current['played_index']!=target_state['country_index']:
                raise RuntimeError('unexpected played country; preserve original request journals')
            game.control(target,initial,request_id=request_prefix+'.restore')
            restored=game.country_status(initial,request_id=request_prefix+'.restored')['state']
            if restored['played_index']!=initial_state['country_index']:
                raise RuntimeError('fixture initial country restoration not observed')

