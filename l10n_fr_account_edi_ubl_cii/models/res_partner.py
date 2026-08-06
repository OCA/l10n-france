# Copyright 2004-2015 Odoo S.A. (https://odoo.com)
# Copyright 2026 Le Filament (https://le-filament.com)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl.html).
from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    invoice_edi_format = fields.Selection(
        selection_add=[("ubl_21_fr", "France E-Invoicing (UBL 2.1)")]
    )

    # -------------------------------------------------------------------------
    # OVERRIDE AND HELPERS
    # -------------------------------------------------------------------------
    def _l10n_fr_is_b2c(self):
        self.ensure_one()
        return not self._l10n_fr_get_siren()

    def _l10n_fr_get_siren(self):
        self.ensure_one()
        id_type, id_value = self._l10n_fr_get_base_identifier()
        if id_type in ("siren", "siret"):
            return id_value[:9]
        return False

    def _l10n_fr_get_base_identifier(self):
        self.ensure_one()
        if self.country_code not in self.env["res.company"]._get_france_country_codes():
            return None, None

        siren_or_siret = self._l10n_fr_get_siret_or_siren()
        if len(siren_or_siret) == 9:
            return "siren", siren_or_siret
        elif len(siren_or_siret) == 14:
            return "siret", siren_or_siret
        elif siren := self._l10n_fr_get_siren_from_vat():
            return "siren", siren
        return None, None

    @api.model
    def _import_retrieve_customer_from_siret(self, customer_values):
        if siret := customer_values.get("siret"):
            return {
                "criteria": [
                    {
                        "domain": [
                            "|",
                            ("siret", "=", siret),
                            ("company_registry", "=", siret),
                        ]
                    }
                ]
            }

    def _get_suggested_pdp_identifier(self):
        self.ensure_one()
        # We suggest the SIREN (even if the SIRET is filled in).
        # "Everyone" will probably have registered the SIREN on annuaire.
        # (Even if they have a SIRET.)
        return self._l10n_fr_get_siren()

    def _get_peppol_endpoint_value(self, country_code, field):
        self.ensure_one()
        if country_code in ("FR", "GP", "MQ", "RE") and field == "peppol_endpoint":
            return self._get_suggested_pdp_identifier()
        return super()._get_peppol_endpoint_value(country_code, field)

    def _build_error_peppol_endpoint(self, eas, endpoint):
        # Extend 'account_edi_ubl_cii' for '0225' endpoint
        if eas != "0225":
            return super()._build_error_peppol_endpoint(eas, endpoint)
        if not self.env["res.company"]._check_pdp_identifier(endpoint):
            return self.env._(
                "The French e-invoicing identifier is not valid. The expected format "
                "is: SIREN, SIREN_SIRET, SIREN_SIRET_CodeRoutage or "
                "SIREN_SuffixeAdressage"
            )

    def _get_edi_builder(self, invoice_edi_format):
        # EXTENDS 'account_edi_ubl_cii'
        if invoice_edi_format == "ubl_21_fr":
            return self.env["account.edi.xml.ubl_21_fr"]
        return super()._get_edi_builder(invoice_edi_format)

    def _get_ubl_cii_formats_info(self):
        # EXTENDS 'account_edi_ubl_cii'
        formats_info = super()._get_ubl_cii_formats_info()
        formats_info["ubl_21_fr"] = {
            "countries": ["FR"],
            "on_peppol": False,
            "sequence": 300,
            "embed_attachments": True,
        }
        return formats_info

    def _get_suggested_invoice_edi_format(self):
        # EXTENDS 'account'
        if self.country_code in ("FR", "GP", "MQ", "RE") and not self._l10n_fr_is_b2c():
            return "ubl_21_fr"
        return super()._get_suggested_invoice_edi_format()
