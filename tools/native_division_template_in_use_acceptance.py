"""Formal10 in-use template fixture using the existing E/F save/clock/audit chain."""
import native_division_template_in_use_actions as domain
from native_division_template_acceptance import main

if __name__=='__main__':main(domain_module=domain,fixture_label='manual-template-in-use')
