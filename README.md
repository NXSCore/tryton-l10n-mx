# Mexican localization for Tryton

[Español](README.es.md)

**Tryton series: 8.2** · Status: **beta** (stamping tested only in the test environment of Finkok)

| Module | What it does |
|---|---|
| [`account_invoice_mx_cfdi`](account_invoice_mx_cfdi) | Electronic invoices (CFDI 4.0), with discounts and global invoices, and payment complements 2.0: generates, seals, stamps, cancels and prints them. Stamps with **Finkok**, or with a simulated PAC for demonstrations. |
| [`account_invoice_mx_export`](account_invoice_mx_export) | Foreign trade complement 2.0 (Comercio Exterior) for the export invoices, with the tariff codes of the SAT. |
| [`account_mx_electronic`](account_mx_electronic) | Electronic accounting of the SAT (Anexo 24 version 1.3): chart of accounts, trial balance, journal entries with the bank data of the payments, account ledger and folio ledger. |
| [`account_mx`](account_mx) | Chart of accounts based on the grouping codes of the SAT, catalog of taxes (VAT, also on imports, income tax, excise and local taxes), transfer of the VAT when the invoices are paid, and the DIOT file. |
| [`account_mx_reports`](account_mx_reports) | Customizable financial statements (financial position, comprehensive income, changes in equity and cash flows), trial balance and aged balance by document, on screen, PDF and spreadsheet. |

The interface is in English and Spanish. The accounts and taxes are in Spanish, as named by the SAT.

## Requirements

- Tryton 8.2
- Python 3.10 or later (tested with 3.12)
- Pango, used by WeasyPrint for the PDF (on Debian and Ubuntu: `libpango-1.0-0 libpangoft2-1.0-0`)

## Installation

```bash
git clone https://github.com/NXSCore/tryton-l10n-mx.git
cd tryton-l10n-mx
python3 -m venv venv
. venv/bin/activate
pip install ./account_invoice_mx_cfdi ./account_mx_electronic ./account_mx ./account_mx_reports ./account_invoice_mx_export
```

Set the [encryption key](account_invoice_mx_cfdi/doc/setup.rst) in `trytond.conf`, make a backup of the
database and activate the modules you need:

```bash
trytond-admin -c trytond.conf -d DATABASE -m -u account_mx account_mx_reports --activate-dependencies
```

Run also `trytond-cron`: it retries the pending stamps and checks the cancellations.

## Documentation

- `account_invoice_mx_cfdi`: [setup](account_invoice_mx_cfdi/doc/setup.rst), [configuration](account_invoice_mx_cfdi/doc/configuration.rst), [usage](account_invoice_mx_cfdi/doc/usage.rst), [design](account_invoice_mx_cfdi/doc/design.rst)
- `account_invoice_mx_export`: [setup](account_invoice_mx_export/doc/setup.rst), [usage](account_invoice_mx_export/doc/usage.rst), [design](account_invoice_mx_export/doc/design.rst)
- `account_mx_electronic`: [setup](account_mx_electronic/doc/setup.rst), [usage](account_mx_electronic/doc/usage.rst), [design](account_mx_electronic/doc/design.rst)
- `account_mx`: [setup](account_mx/doc/setup.rst), [usage](account_mx/doc/usage.rst), [design](account_mx/doc/design.rst)
- `account_mx_reports`: [usage](account_mx_reports/doc/usage.rst), [design](account_mx_reports/doc/design.rst)

The [README in Spanish](README.es.md) is a complete guide for users in Mexico.

## Demonstration

It needs `uv` and `npm`. Each run of `setup.sh` deletes and creates again a SQLite database with sample data.

```bash
cd env
./setup.sh
./run.sh      # http://localhost:8010, user admin, password admin
```

## Tests

From outside of the repository, with `proteus~=8.2.0` and `trytond_sale_discount~=8.2.0` installed:

```bash
for m in account_invoice_mx_cfdi account_mx_electronic account_mx account_mx_reports; do
  DB_NAME=:memory: python -m unittest discover -s trytond.modules.$m
done
```

## Not supported yet

- Foreign trade complement
- Excise tax (IEPS) on imports, and tax credit of certified companies
- Income tax withheld from residents abroad
- Aged balances with the Mexican format

## License

GPL-3.0-or-later. See `COPYRIGHT` and `LICENSE`.
