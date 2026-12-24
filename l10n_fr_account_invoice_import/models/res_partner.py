# Copyright 2025-2026 Akretion France (https://www.akretion.com/)
# @author: Alexis de Lattre <alexis.delattre@akretion.com>
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.model
    def _invoice_import_partner_update_keys(self):
        keys = super()._invoice_import_partner_update_keys()
        keys += ["l10n_fr_siren", "l10n_fr_siret"]
        return keys
