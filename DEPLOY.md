# Putting Snake Battle online with AWS

There are two ways. The first puts up the page where you play against computer snakes, and is meant to cost nothing. The second is a server for playing live with other people, for about $20 a month.

# The free way

The game runs inside each player's browser, so AWS only hands out files: S3 keeps them and CloudFront delivers them.

**The setup has been checked against AWS's rules on one computer, but not run on AWS yet.**

## What it costs, checked in January 2027

CloudFront's **$0 plan** includes 1 million requests, 100 GB and the firewall each month, never charges for going over, and covers the storage. Opening the game takes about 20 requests. The expected bill is **$0.00**. While it's being set up, a few minutes of the firewall can come before the $0 plan starts, which is less than one cent.

If the $0 plan can't be turned on, AWS undoes the whole setup, so it never runs at normal prices. AWS also sends an email when the account has cost one cent.

## 1. Get an account ready

Sign in at [aws.amazon.com](https://aws.amazon.com/). If you've had an account before, open **Billing and Cost Management** first and check that nothing old is still running.

The account has to be on the **Paid** plan. That name only means AWS may charge the card for things that cost money. AWS doesn't allow CloudFront's $0 plan on accounts that use the Free plan.

## 2. Turn it on

At the top right, choose **US East (N. Virginia)**. Then open **CloudShell**, the `>_` button at the top. It's a terminal that is already signed in, so you never have to make or save any keys. Run:

```bash
git clone https://github.com/gaolihao/snake-battle.git
cd snake-battle
python3 deploy/aws/run.py up
```

It asks for an email address for cost warnings, and prints the web address about 10 minutes later.

## 3. Look after it

| To do this | Run |
|---|---|
| Update to the newest version | `git pull && python3 deploy/aws/run.py up` |
| **Delete all of it** | `python3 deploy/aws/run.py down` |

If `down` says some of it is still there, run it again a few minutes later. AWS sometimes takes a while to let go of the $0 plan.

# The server

One small server runs everything: the game, PostgreSQL, and Caddy, which handles HTTPS.

**Cost, checked in December 2026.** A new AWS account on the Free plan gets $100 of credit and isn't charged anything. The server uses about $20 of it a month: $15 for a `t3.small`, $4 for its address and $1 for 16 GB of disk. After 6 months, or when the credit is used up, AWS closes the account by itself unless you upgrade it to a paid plan. People who have already had an AWS account don't get this.

## 1. Create the account

Go to [aws.amazon.com/free](https://aws.amazon.com/free/), create an account and keep the **Free** plan.

## 2. Start the server

At the top right, choose the region nearest to you, such as **US West (Oregon)**. Open **EC2 > Launch instance**:

| Setting | Choose |
|---|---|
| Name | `snake-battle` |
| Image | Ubuntu Server 24.04 LTS |
| Instance type | `t3.small` |
| Key pair | Proceed without a key pair |
| Network | Turn off SSH. Turn on HTTPS and HTTP from the internet |
| Storage | 16 GB, gp3 |
| Advanced details > User data | The two lines below |

```bash
#!/bin/bash
curl -fsSL https://raw.githubusercontent.com/gaolihao/snake-battle/main/deploy/setup.sh | bash
```

Select **Launch instance**. The server installs everything itself, which takes about 5 minutes.

## 3. Play

Copy the server's **Public IPv4 address**, change the dots to dashes and add `.sslip.io`. For `203.0.113.7`, open `https://203-0-113-7.sslip.io`.

To let your own public page play on it, set `PUBLIC_PAGE` in `deploy/compose.online.yaml` to the page's website, and `SERVER` in `scripts/build_page.py` to the server's address. Then build the page again.

## Looking after it

To run commands on the server, first let the browser terminal in: open the server's **Security** tab, select its security group, and add an inbound rule for **SSH** whose source is the prefix list named `com.amazonaws.<region>.ec2-instance-connect`. Then select **Connect > EC2 Instance Connect**.

| To do this | Run |
|---|---|
| Update to the newest version | `sudo bash /opt/snake-battle/deploy/setup.sh` |
| See how the setup went | `sudo tail -50 /var/log/cloud-init-output.log` |
| See what the game is doing | `cd /opt/snake-battle && sudo docker compose logs --tail 50 game` |
| Back up the database | `cd /opt/snake-battle && sudo docker compose exec -T db pg_dump -U game game > ~/backup.sql` |

- An update restarts the game, so everyone has to join again. Their runs are saved first.
- **Restarting** the server keeps its address. **Stopping** and starting it gives a new one, so run the update command again afterwards.
- To stop using credit, **terminate** the server. That deletes the scores too.
