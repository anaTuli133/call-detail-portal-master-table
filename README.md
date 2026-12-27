# Call Detail Portal / Master Portal

A Flask web portal for authorised staff: Data Warehouse reports, network alarms, customer care visit reports, leave applications and user management. Each user sees only the tabs the admin has given.

## Features

| Tab | What it does |
|---|---|
| **Voice** | Outgoing and incoming call records for up to 500 numbers (typed or uploaded), CSV and Excel download |
| **Data** | Mobile data session records |
| **Revenue** | Month-wise or day-wise revenue, for each site or all sites total, with AVG REV |
| **SIM Activation** | Chnl-Total, Zone (DLR) wise and DLR wise reports |
| **SIM Dereg** | Deregistrations by channel |
| **Active Subs** | Current count of active subscribers |
| **ALARM** | 2G-NOK and 3G-NOK alarms |
| **CRM VISIT** | Visit form, visit list, visitor summary, Excel download |
| **MELA SIM SALE** | Link to a separate sales portal |
| **LEAVE** | Leave application form, balance, printing and admin report |
| **Admin** | Users, tab access, sign-in method, designations, departments, customer care list |

Sign-in: SMS OTP or password for users, username and password for the admin.

## Screenshots

Names, mobile numbers, addresses and business figures are blurred.

### User sign-in

![User sign-in](screenshots/01-login.png)

### Password sign-in

![Password sign-in](screenshots/02-password.png)

### OTP code

![OTP code](screenshots/03-otp.png)

### Admin sign-in

![Admin sign-in](screenshots/04-admin-login.png)

### Voice

![Voice](screenshots/05-voice.png)

### Data

![Data](screenshots/06-data.png)

### Revenue

![Revenue](screenshots/07-revenue.png)

### SIM Activation: Chnl-Total

![SIM Activation: Chnl-Total](screenshots/08-sim-chnl.png)

### SIM Activation: Zone wise

![SIM Activation: Zone wise](screenshots/09-sim-zone.png)

### SIM Dereg

![SIM Dereg](screenshots/10-sim-dereg.png)

### Active Subs

![Active Subs](screenshots/11-active-subs.png)

### ALARM

![ALARM](screenshots/12-alarm.png)

### CRM: new visit

![CRM: new visit](screenshots/13-crm-new.png)

### CRM: all visits

![CRM: all visits](screenshots/14-crm-visits.png)

### CRM: summary

![CRM: summary](screenshots/15-crm-summary.png)

### MELA SIM SALE

![MELA SIM SALE](screenshots/16-mela.png)

### Leave form

![Leave form](screenshots/17-leave-form.png)

### Leave form: balance and approval

![Leave form: balance and approval](screenshots/18-leave-sign.png)

### Leave report

![Leave report](screenshots/19-leave-report.png)

### Admin

![Admin](screenshots/20-admin.png)

### Customer care list

![Customer care list](screenshots/21-admin-points.png)

### Users

![Users](screenshots/22-admin-users.png)

### Tab access

![Tab access](screenshots/23-tab-access.png)

## Tech stack

Python 3, Flask, Oracle (python-oracledb), SQLite, paramiko, openpyxl, HTML, CSS and plain JavaScript.

## Getting started

```bash
pip install -r requirements.txt
cp config.example.py config.py     # then edit config.py
python app.py
```

Open http://localhost:5162/login/user.

To try the sign-in without an SMS gateway, set `OTP_CONSOLE_MODE = True`; the code is printed in the terminal. The report tabs need your own Oracle databases with matching tables. Visitor names and customer care points in this repository are sample data.

Run the portal as a single process, because OTP codes are kept in memory.

## Security notes

- Never commit `config.py`, `secret.key`, the `*.db` files or logs (they are in `.gitignore`).
- Use HTTPS in production.

## Documentation

See [Call_Detail_Portal_Documentation.pdf](Call_Detail_Portal_Documentation.pdf).

## Author

**Anamika Saha**, BI & Data Platform Engineer
