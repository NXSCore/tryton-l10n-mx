# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"Stamping and cancellation, shared by invoices and payment complements"
import datetime as dt
from zoneinfo import ZoneInfo

from trytond.i18n import gettext
from trytond.model import fields
from trytond.model.exceptions import AccessError
from trytond.pyson import Eval

from . import cfdi
from .catalogs import CFDI_STATE, MOTIVO_CANCELACION
from .exceptions import CFDIError
from .pac import PACError, PACRejected

CFDI_FIELDS = [
    'mx_cfdi_state', 'mx_cfdi_error', 'mx_cfdi_signed', 'mx_cfdi_uuid',
    'mx_cfdi_date', 'mx_cfdi_xml', 'mx_cancel_motivo']


class ComprobanteMixin:
    """Record with a CFDI.

    The model must have `company` and implement `mx_get_comprobante`.
    """
    __slots__ = ()

    mx_cfdi_state = fields.Selection(
        CFDI_STATE, "CFDI State", readonly=True)
    mx_cfdi_error = fields.Text(
        "PAC Message", readonly=True,
        states={'invisible': ~Eval('mx_cfdi_error')})
    # Stored before calling the PAC: if the response is lost, sending exactly
    # the same XML again recovers the stamp instead of creating another one.
    mx_cfdi_signed = fields.Binary("Sealed XML not Stamped", readonly=True)
    mx_cfdi_uuid = fields.Char("Fiscal Folio (UUID)", readonly=True)
    mx_cfdi_date = fields.Char("Stamping Date", readonly=True)
    mx_cfdi_xml = fields.Binary(
        "CFDI XML", readonly=True, filename='mx_cfdi_filename')
    mx_cfdi_filename = fields.Function(
        fields.Char("XML Name"), 'get_mx_cfdi_filename')
    mx_cancel_motivo = fields.Selection(
        MOTIVO_CANCELACION, "Cancellation Reason",
        states={
            'invisible': ~Eval('mx_cfdi_uuid'),
            'readonly': Eval('mx_cfdi_state') != 'stamped',
            })

    def get_mx_cfdi_filename(self, name):
        if self.mx_cfdi_uuid:
            return '%s.xml' % self.mx_cfdi_uuid

    def _mx_now(self):
        "Local time of the issuer"
        tz = ZoneInfo(self.company.timezone or 'America/Mexico_City')
        return dt.datetime.now(tz).replace(microsecond=0, tzinfo=None)

    def mx_get_comprobante(self):
        raise NotImplementedError

    def mx_build_signed_xml(self):
        csd = self.company.mx_get_csd()
        root = cfdi.build(self.mx_get_comprobante(), csd)
        cfdi.sign(root, csd, self.company.mx_cadena_xslt or None)
        return cfdi.to_bytes(root)

    @classmethod
    def _mx_prepare_stamp(cls, records):
        """Seal the vouchers and queue their stamping.

        The PAC is called in another transaction, after this one is committed:
        a stamp can not be undone with a rollback.
        """
        for record in records:
            if not record.mx_cfdi_signed:
                record.mx_cfdi_signed = record.mx_build_signed_xml()
            record.mx_cfdi_state = 'to_stamp'
            record.mx_cfdi_error = None
        cls.save(records)
        for record in records:
            cls.__queue__._mx_stamp([record])

    @classmethod
    def _mx_stamp(cls, records):
        "Stamp sealed vouchers; the errors of the PAC are not raised"
        cls.lock(records)
        for record in cls.browse(records):
            if record.mx_cfdi_state != 'to_stamp' or record.mx_cfdi_uuid:
                continue
            signed = bytes(record.mx_cfdi_signed)
            try:
                stamped = record.company.mx_get_pac().stamp(signed)
                tfd = cfdi.read_tfd(stamped)
                if not tfd or tfd['SelloCFD'] != cfdi.read_sello(signed):
                    raise PACError(gettext(
                            'account_invoice_mx_cfdi.msg_pac_other_stamp'))
            except PACRejected as error:
                # Fix the data and seal it again with the button
                record.mx_cfdi_state = 'error'
                record.mx_cfdi_error = str(error)
                record.mx_cfdi_signed = None
            except (PACError, CFDIError) as error:
                # Temporary: the scheduled task sends the same XML again
                record.mx_cfdi_error = str(error)
            else:
                record.mx_cfdi_xml = stamped
                record.mx_cfdi_uuid = tfd['UUID']
                record.mx_cfdi_date = tfd['FechaTimbrado']
                record.mx_cfdi_state = 'stamped'
                record.mx_cfdi_error = None
                record.mx_cfdi_signed = None
            record.save()

    @classmethod
    def _mx_retry(cls):
        "Queue the pending stamps and cancellations"
        for record in cls.search([('mx_cfdi_state', '=', 'to_stamp')]):
            cls.__queue__._mx_stamp([record])
        for record in cls.search([('mx_cfdi_state', '=', 'cancel_pending')]):
            cls.__queue__._mx_check_cancel([record])

    def _mx_cancel_sat(self, sustitucion=None):
        "Request the cancellation and return its status"
        if not self.mx_cancel_motivo:
            raise AccessError(gettext(
                    'account_invoice_mx_cfdi.msg_cancel_motivo',
                    invoice=self.rec_name))
        try:
            result = self.company.mx_get_pac().cancel(
                self.company.mx_get_csd(), self.mx_cfdi_uuid,
                self.company.party.mx_rfc, self.mx_cancel_motivo,
                sustitucion)
        except PACError as error:
            raise CFDIError(gettext(
                    'account_invoice_mx_cfdi.msg_pac_error',
                    invoice=self.rec_name, error=str(error))) from error
        return result if result == 'cancelled' else self._mx_sat_status()

    def _mx_set_cancel_status(self, status):
        self.mx_cfdi_error = None
        if status == 'cancelled':
            self.mx_cfdi_state = 'cancelled'
        elif status in {'rejected', 'not_cancelable'}:
            self.mx_cfdi_state = 'stamped'
            self.mx_cfdi_error = gettext(
                'account_invoice_mx_cfdi.msg_cancel_%s' % status)
        else:
            # The recipient still has to accept: the voucher remains valid in
            # Tryton until the SAT confirms
            self.mx_cfdi_state = 'cancel_pending'

    def _mx_sat_status(self):
        root = cfdi.parse(bytes(self.mx_cfdi_xml))
        try:
            return self.company.mx_get_pac().status(
                self.mx_cfdi_uuid,
                root.find('{*}Emisor').get('Rfc'),
                root.find('{*}Receptor').get('Rfc'),
                root.get('Total'))
        except PACError:
            return 'unknown'

    @classmethod
    def _mx_check_cancel(cls, records):
        """Check the pending cancellations with the SAT.

        Return the records whose cancellation was confirmed.
        """
        cancelled = []
        for record in records:
            if record.mx_cfdi_state != 'cancel_pending':
                continue
            status = record._mx_sat_status()
            record._mx_set_cancel_status(status)
            if status == 'cancelled':
                cancelled.append(record)
        cls.save(records)
        return cancelled
