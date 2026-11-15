"""Explicit recruitment fixture; reuses mature E/F proposal, seal and journal flow."""
import native_recruitment_actions as domain
from native_division_template_acceptance import main

if __name__ == '__main__':
    main(domain_module=domain, fixture_label='manual-recruitment')
