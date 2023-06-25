# Worked examples

Every `$ voltline ...` line below is executed by the test suite, in
order, against a fresh database. If an example drifts from the real
CLI, the suite fails.

## Set up a site and charge a driver

```console
$ voltline --db example.db init
$ voltline --db example.db --actor ops site create --name "Harbour Yard" --code HARBOUR --grid-capacity-kw 400 --status active
$ voltline --db example.db --actor ops charge-point create --site-id 1 --serial CP-001 --max-power-kw 150 --status online
$ voltline --db example.db --actor ops connector create --charge-point-id 1 --label A --standard ccs --max-power-kw 150
$ voltline --db example.db --actor ops tariff create --name Standard --energy-rate-cents-per-kwh 45 --session-fee-cents 50 --idle-fee-cents-per-min 10 --idle-grace-min 5 --status active
$ voltline --db example.db --actor ops customer create --name "Ada Driver" --email ada@example.com --credit-limit-cents 10000
$ voltline --db example.db --actor ops tariff quote 1 --energy-mwh 20000000 --at 2026-12-25T10:00:00Z
$ voltline --db example.db --actor ops session start --connector-id 1 --customer-id 1 --tariff-id 1 --start-meter-mwh 1000000 --at 2026-12-25T10:00:00Z
$ voltline --db example.db --actor ops session meter 1 --meter-mwh 11000000 --power-kw-milli 120000
$ voltline --db example.db --actor ops session energy 1
$ voltline --db example.db --actor ops session stop 1 --end-meter-mwh 21000000 --idle-minutes 15 --at 2026-12-25T11:00:00Z
$ voltline --db example.db customer statement 1
```

The session delivers 20 kWh at 45 cents/kWh (900), plus a 50-cent
session fee and 10 billable idle minutes at 10 cents (100): 1050 cents
moves onto the customer balance.

## Reserve, invoice and pay

```console
$ voltline --db example.db --actor ops reservation book --connector-id 1 --customer-id 1 --starts-at 2026-12-26T09:00:00Z --ends-at 2026-12-26T10:00:00Z --hold-fee-cents 200
$ voltline --db example.db reservation upcoming --customer-id 1 --at 2026-12-25T12:00:00Z
$ voltline --db example.db --actor ops invoice generate --customer-id 1 --from 2026-12-01 --to 2026-12-31
$ voltline --db example.db --actor ops invoice issue 1
$ voltline --db example.db --actor ops payment record --customer-id 1 --amount-cents 1050 --method card --invoice-id 1 --reference PAY-1
$ voltline --db example.db invoice show 1
```

## Operate the network

```console
$ voltline --db example.db --actor ops charge-point heartbeat 1 --at 2026-12-25T12:00:00Z
$ voltline --db example.db site availability 1
$ voltline --db example.db site load-status 1 --at 2026-12-25T12:00:00Z
$ voltline --db example.db site capacity-plan 1 --additional-connectors 2 --connector-kw 150
$ voltline --db example.db --actor ops fault open --charge-point-id 1 --code LED_DIM --severity low
$ voltline --db example.db --actor ops fault resolve 1
$ voltline --db example.db report run revenue-by-site --from 2026-12-01 --to 2026-12-31
$ voltline --db example.db report run session-statistics --from 2026-12-01 --to 2026-12-31
$ voltline --db example.db audit list --entity session --limit 5
$ voltline --db example.db healthcheck
$ voltline --db example.db metrics
```

## Keys, transfer and backup

```console
$ voltline --db example.db --actor ops api-key issue --label fleet-app --customer-id 1 --scopes read,charge
$ voltline --db example.db api-key list
$ voltline --db example.db transfer schema
$ voltline --db example.db transfer export example-export.json --entities site,tariff
$ voltline --db example.db --actor ops backup create example-backup.db
$ voltline --db example.db backup verify example-backup.db
```
