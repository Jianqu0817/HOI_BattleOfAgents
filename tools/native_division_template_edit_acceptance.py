"""Formal support-edit player fixture using the existing save/clock/audit runner."""
import native_division_template_edit_actions as domain
from native_division_template_acceptance import main

if __name__ == '__main__': main(domain_module=domain, fixture_label='manual-template-edit')
