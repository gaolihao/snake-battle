# Putting Snake Battle online with AWS

One small server runs everything: the game, PostgreSQL, and Caddy, which handles HTTPS.

## 1. Before you start

1. Create an AWS account at aws.amazon.com. It asks for a card.
2. **Set a spending alert first.** In the AWS console, open **Billing and Cost Management > Budgets**, and create a monthly budget with an email alert at an amount you're happy to pay. A budget warns you, but it doesn't stop the server.

## 2. Make the server

In **EC2 > Launch instance**, choose:

- **Image**: Ubuntu Server 24.04 LTS
- **Type**: `t3.small` (2 GB of memory). The page shows the price.
- **Key pair**: create one and keep the downloaded file safe
- **Network**: allow SSH from **My IP** only, and allow HTTP and HTTPS from anywhere
- **Storage**: 16 GB

Then open **Elastic IPs**, allocate an address and connect it to the server, so its address doesn't change.

## 3. Choose an address

HTTPS needs a name, not only numbers. If you have a domain, add an `A` record that points to the server's IP. If you don't, `sslip.io` gives any IP a free name: for `203.0.113.7`, use `203-0-113-7.sslip.io`.

## 4. Install and start

Connect with **EC2 > your server > Connect**, or with `ssh`. Then:

```bash
curl -fsSL https://get.docker.com | sudo sh
git clone https://github.com/gaolihao/snake-battle.git
cd snake-battle
```

If the repository is private, GitHub asks for a login here. A read-only **deploy key** (in the repository's settings) is the safest choice.

Make the settings file, with your own address in place of the example:

```bash
echo "DOMAIN=203-0-113-7.sslip.io" > .env
echo "DB_PASSWORD=$(openssl rand -hex 24)" >> .env
chmod 600 .env
echo "COMPOSE_FILE=compose.yaml:deploy/compose.online.yaml" >> .env
sudo docker compose up --build --detach
```

Open `https://` and your address. The certificate can take a minute the first time.

## 5. Looking after it

| To do this | Run |
|---|---|
| Update to the newest version | `git pull && sudo docker compose up --build --detach` |
| See what it's doing | `sudo docker compose logs --tail 50 game` |
| See people, delays and more | `sudo docker compose exec game python -c "import urllib.request as u; print(u.urlopen('http://localhost:8200/metrics').read().decode())"` |
| Back up the database | `sudo docker compose exec -T db pg_dump -U game game > backup.sql` |

An update restarts the game, so everyone has to join again. Their runs are saved first.

To stop paying, terminate the server **and** release the Elastic IP, because AWS charges for an address even when nothing uses it.
