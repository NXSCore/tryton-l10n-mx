# This file is part of account_invoice_mx_cfdi.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Timbrado y cancelación, comunes a facturas y complementos de pago."""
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
    """Registro con un CFDI.

    El modelo debe tener `company` e implementar `mx_get_comprobante`.
    """
    __slots__ = ()

    mx_cfdi_state = fields.Selection(
        CFDI_STATE, "Estado CFDI", readonly=True)
    mx_cfdi_error = fields.Text(
        "Mensaje del PAC", readonly=True,
        states={'invisible': ~Eval('mx_cfdi_error')})
    # Se guarda antes de llamar al PAC: si se pierde la respuesta, reenviar
    # exactamente el mismo XML recupera el timbre en lugar de crear otro.
    mx_cfdi_signed = fields.Binary("XML sellado sin timbrar", readonly=True)
    mx_cfdi_uuid = fields.Char("Folio Fiscal (UUID)", readonly=True)
    mx_cfdi_date = fields.Char("Fecha de Timbrado", readonly=True)
    mx_cfdi_xml = fields.Binary(
        "XML CFDI", readonly=True, filename='mx_cfdi_filename')
    mx_cfdi_filename = fields.Function(
        fields.Char("Nombre XML"), 'get_mx_cfdi_filename')
    mx_cancel_motivo = fields.Selection(
        MOTIVO_CANCELACION, "Motivo de Cancelación",
        states={
            'invisible': ~Eval('mx_cfdi_uuid'),
            'readonly': Eval('mx_cfdi_state') != 'stamped',
            })

    def get_mx_cfdi_filename(self, name):
        if self.mx_cfdi_uuid:
            return '%s.xml' % self.mx_cfdi_uuid

    def _mx_now(self):
        "Hora local del emisor"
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
        """Sella los comprobantes y encola su timbrado.

        El PAC se llama en otra transacción, después de confirmar esta: un
        timbre no se puede deshacer con un rollback.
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
        "Timbra comprobantes ya sellados; no lanza los errores del PAC"
        cls.lock(records)
        for record in cls.browse(records):
            if record.mx_cfdi_state != 'to_stamp' or record.mx_cfdi_uuid:
                continue
            signed = bytes(record.mx_cfdi_signed)
            try:
                stamped = record.company.mx_get_pac().stamp(signed)
                tfd = cfdi.read_tfd(stamped)
                if not tfd or tfd['SelloCFD'] != cfdi.read_sello(signed):
                    raise PACError(
                        "El timbre recibido no corresponde al comprobante")
            except PACRejected as error:
                # Se corrige el dato y se vuelve a sellar con el botón
                record.mx_cfdi_state = 'error'
                record.mx_cfdi_error = str(error)
                record.mx_cfdi_signed = None
            except (PACError, CFDIError) as error:
                # Temporal: la tarea programada reenvía el mismo XML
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
        "Encola los timbres y las cancelaciones que quedaron pendientes"
        for record in cls.search([('mx_cfdi_state', '=', 'to_stamp')]):
            cls.__queue__._mx_stamp([record])
        for record in cls.search([('mx_cfdi_state', '=', 'cancel_pending')]):
            cls.__queue__._mx_check_cancel([record])

    def _mx_cancel_sat(self, sustitucion=None):
        "Pide la cancelación y devuelve su estatus"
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
            # Falta que el receptor acepte: el comprobante sigue vigente en
            # Tryton hasta que el SAT confirme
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
        """Consulta en el SAT las cancelaciones pendientes.

        Devuelve los registros cuya cancelación se confirmó.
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
