# Putting Snake Battle online with AWS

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
