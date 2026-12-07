# Copyright 2026 Akretion France (https://www.akretion.com/)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import logging

from odoo.tools.sql import column_exists

_logger = logging.getLogger(__name__)

# Codes accepted by account.tax.ubl_cii_tax_category_code (account_edi_ubl_cii)
UBL_CII_CATEGORY_CODES = ("AE", "E", "S", "Z", "G", "O", "K", "L", "M", "B")


def migrate(cr, version):
    """
    This migrates UNECE codes defined in <=v18 in the fields of the OCA module
    `account_tax_unece` to the fields of native `ubl_cii_tax_category_code` to
    which we switch as of v20.0.
    """
    if not version or not column_exists(cr, "account_tax", "unece_categ_id"):
        # Stop if `account_tax_unece` was not installed
        return
    cr.execute(
        """
        UPDATE account_tax tax
        SET ubl_cii_tax_category_code = categ.code
        FROM unece_code_list categ
        WHERE tax.unece_categ_id = categ.id
            AND tax.ubl_cii_tax_category_code IS NULL
            AND categ.code IN %s
        """,
        (UBL_CII_CATEGORY_CODES,),
    )
    _logger.info(
        "%s taxes: ubl_cii_tax_category_code set from unece_categ_id", cr.rowcount
    )
