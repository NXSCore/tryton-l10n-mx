# This file is part of account_mx.  The COPYRIGHT file at the
# top level of this repository contains the full copyright notices and
# license terms.
"""Batch file of the DIOT, for the periods from 2025.

This file does not use the database.  The fields and their order are those of
the "Instructivo para el armado del archivo de carga masiva" of the SAT, of
January 2025.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

NACIONAL, EXTRANJERO, GLOBAL = '04', '05', '15'
RFC_GLOBAL = 'XAXX010101000'
# Operation types allowed for each type of third party
OPERACIONES = {
    NACIONAL: {'02', '03', '06', '08', '85'},
    EXTRANJERO: {'02', '03', '07'},
    GLOBAL: {'87'},
    }
# Activities with VAT: each one has its value, returns and VAT
GRAVADOS = [
    'norte', 'sur', 'iva16', 'importacion_bienes', 'importacion_servicios']
# How the VAT is credited.  The one with a proportion goes in both sections
ACREDITABLE = ['gravadas', 'proporcion']
NO_ACREDITABLE = ['proporcion', 'requisitos', 'exentas', 'no_objeto']
# The other amounts only have one field
OTROS = [
    'retenido', 'importacion_exenta', 'exento', 'cero', 'no_objeto',
    'no_objeto_extranjero']
OTRO_PAIS = 'ZZZ'
# The instructions say 2 positions but its catalog and example use 3
PAISES = set("""
    ABW AFG AGO AIA ALA ALB AND ARE ARG ARM ASM ATA ATF ATG AUS AUT AZE
    BDI BEL BEN BES BFA BGD BGR BHR BHS BIH BLM BLR BLZ BMU BOL BRA BRB
    BRN BTN BVT BWA CAF CAN CCK CHE CHL CHN CIV CMR COD COG COK COL COM
    CPV CRI CUB CUW CXR CYM CYP CZE DEU DJI DMA DNK DOM DZA ECU EGY ERI
    ESH ESP EST ETH FIN FJI FLK FRA FRO FSM GAB GBR GEO GGY GHA GIB GIN
    GLP GMB GNB GNQ GRC GRD GRL GTM GUF GUM GUY HKG HMD HND HRV HTI HUN
    IDN IMN IND IOT IRL IRN IRQ ISL ISR ITA JAM JEY JOR JPN KAZ KEN KGZ
    KHM KIR KNA KOR KWT LAO LBN LBR LBY LCA LIE LKA LSO LTU LUX LVA MAC
    MAF MAR MCO MDA MDG MDV MHL MKD MLI MLT MMR MNE MNG MNP MOZ MRT MSR
    MTQ MUS MWI MYS MYT NAM NCL NER NFK NGA NIC NIU NLD NOR NPL NRU NZL
    OMN PAK PAN PCN PER PHL PLW PNG POL PRI PRK PRT PRY PSE PYF QAT REU
    ROU RUS RWA SAU SDN SEN SGP SGS SHN SJM SLB SLE SLV SMR SOM SPM SRB
    SSD STP SUR SVK SVN SWE SWZ SXM SYC SYR TCA TCD TGO THA TJK TKL TKM
    TLS TON TTO TUN TUR TUV TWN TZA UGA UKR UMI URY USA UZB VAT VCT VEN
    VGB VIR VNM VUT WLF WSM YEM ZAF ZMB ZWE
    """.split())


def entero(value):
    return int(Decimal(value).quantize(Decimal(1), ROUND_HALF_UP))


def texto(value, size):
    return ' '.join((value or '').replace('|', ' ').split())[:size].strip()


def _amounts():
    return defaultdict(Decimal)


@dataclass
class Renglon:
    tipo_tercero: str
    operacion: str
    rfc: str = ''
    id_fiscal: str = ''
    nombre: str = ''
    pais: str = ''
    lugar: str = ''
    # Amounts by activity
    valor: dict = field(default_factory=_amounts)
    devoluciones: dict = field(default_factory=_amounts)
    otros: dict = field(default_factory=_amounts)
    # VAT, net of returns, by (activity, how it is credited)
    iva: dict = field(default_factory=_amounts)

    def cerrar(self, proporcion=None):
        """Round to pesos and return what can not be declared.

        The returns can not exceed the value, so the excess, for example of a
        purchase of a previous month, is returned and must be declared in
        another way.
        """
        exceso = Decimal(0)
        valor, devoluciones, acreditable, no_acreditable = {}, {}, {}, {}
        for actividad in GRAVADOS:
            pagado = self.valor.get(actividad, Decimal(0))
            devuelto = self.devoluciones.get(actividad, Decimal(0))
            # A payment removed from an invoice of a previous month
            if pagado < 0:
                pagado, devuelto = Decimal(0), devuelto - pagado
            # The same with a credit note
            if devuelto < 0:
                pagado, devuelto = pagado - devuelto, Decimal(0)
            sobra = max(devuelto - pagado, Decimal(0))
            exceso += sobra
            valor[actividad] = entero(pagado)
            devoluciones[actividad] = entero(devuelto - sobra)
            for trato in ['gravadas', *NO_ACREDITABLE]:
                iva = self.iva.get((actividad, trato), Decimal(0))
                iva = entero(max(iva, Decimal(0))) if not sobra else 0
                if trato == 'gravadas':
                    acreditable[actividad, trato] = iva
                elif trato == 'proporcion':
                    parte = entero(iva * (proporcion or Decimal(0)))
                    acreditable[actividad, trato] = parte
                    no_acreditable[actividad, trato] = iva - parte
                else:
                    no_acreditable[actividad, trato] = iva
        otros = {}
        for nombre in OTROS:
            importe = self.otros.get(nombre, Decimal(0))
            if importe < 0:
                exceso -= importe
            otros[nombre] = entero(max(importe, Decimal(0)))
        self.valor, self.devoluciones = valor, devoluciones
        self.acreditable, self.no_acreditable = acreditable, no_acreditable
        self.otros = otros
        return exceso

    @property
    def importes(self):
        "The 46 amounts, after `cerrar`"
        result = []
        for actividad in GRAVADOS:
            result += [self.valor[actividad], self.devoluciones[actividad]]
        for actividad in GRAVADOS:
            result += [self.acreditable[actividad, t] for t in ACREDITABLE]
        for actividad in GRAVADOS:
            result += [
                self.no_acreditable[actividad, t] for t in NO_ACREDITABLE]
        return result + [self.otros[nombre] for nombre in OTROS]

    def linea(self):
        extranjero = self.tipo_tercero == EXTRANJERO
        campos = [self.tipo_tercero, self.operacion, self.rfc]
        campos += [
            texto(self.id_fiscal, 40), texto(self.nombre, 300), self.pais,
            texto(self.lugar, 300) if self.pais == OTRO_PAIS else '',
            ] if extranjero else [''] * 4
        campos += [str(i) if i else '' for i in self.importes]
        campos.append('01')  # The vouchers were given tax effects
        return '|'.join(campos)


def archivo(renglones):
    return '\r\n'.join(r.linea() for r in renglones).encode('utf-8')
