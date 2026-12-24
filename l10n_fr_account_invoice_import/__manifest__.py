# Copyright 2026 Akretion France (http://www.akretion.com/)
# @author: Alexis de Lattre <alexis.delattre@akretion.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": "Invoice Import for France",
    "version": "20.0.1.0.0",
    "category": "Localisation",
    "license": "AGPL-3",
    "summary": "France-specific module to import invoices",
    "author": "Akretion,Odoo Community Association (OCA)",
    "maintainers": ["alexis-via"],
    "website": "https://github.com/OCA/l10n-france",
    "depends": [
        "account_invoice_import",
        "l10n_fr_siret",
        "l10n_fr_account",
    ],
    "auto_install": True,
    "installable": True,
}
