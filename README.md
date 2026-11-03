# Unbound Dynamic Inventory Plugin for Ansible

An Ansible dynamic inventory plugin that extracts hosts from Unbound DNS configuration files. This plugin reads `local-data` A records from `unbound.conf` files and creates an Ansible inventory, allowing you to use all hosts defined in your Unbound DNS configuration as an inventory source.

*Available as part of the `slibonati.unbound` Ansible collection.*

## Features

- Reads hosts from Unbound configuration files by extracting `local-data` A records
- Supports reading from local file or remote server via SSH
- Automatically deduplicates hosts by IP (prefers FQDNs over short hostnames)
- Sets `ansible_host` variable to the IP address from the DNS configuration
- Supports excluding IP addresses, such as shared application virtual IPs
- Works seamlessly with `ansible-playbook` and `ansible-inventory`

## Installation

### From Ansible Galaxy

Install from [Ansible Galaxy](https://galaxy.ansible.com/ui/repo/published/slibonati/unbound/):

```bash
ansible-galaxy collection install slibonati.unbound
```

### From Source

```bash
# Clone the repository
git clone https://github.com/slibonati/ansible-inventory-unbound.git
cd ansible-inventory-unbound

# Build the collection
ansible-galaxy collection build

# Install the collection
ansible-galaxy collection install slibonati-unbound-*.tar.gz -f
```

## Requirements

- Ansible 2.9 or later
- Python 3
- Unbound DNS server with `local-data` entries in `unbound.conf`
- SSH access to the DNS server (if using remote mode)
- Read access to the `unbound.conf` file

## Usage

### Basic Example: Local File

If Ansible is running on the same server as Unbound:

```yaml
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_conf_path: /etc/unbound/unbound.conf
```

### Remote Server via SSH

Read from a remote Unbound DNS server:

```yaml
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_server: dns.example.com
unbound_conf_path: /etc/unbound/unbound.conf
unbound_user: ansible
unbound_ssh_key: ~/.ssh/id_rsa
unbound_use_sudo: true
```

### Custom SSH Port

```yaml
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_server: 192.168.1.10
unbound_conf_path: /etc/unbound/unbound.conf
unbound_user: unbound
unbound_ssh_port: 2222
unbound_use_sudo: false
```

### Add Hosts to a Custom Group

```yaml
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_conf_path: /etc/unbound/unbound.conf
unbound_group: unbound_hosts
```

### Exclude Service Addresses

Use `unbound_exclude_ips` to keep shared service addresses out of a machine inventory:

```yaml
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_server: dns.example.com
unbound_exclude_ips:
  - "192.168.1.46"  # Shared reverse-proxy virtual IP
```

All A records pointing to an excluded IP are filtered before deduplication, so another alias cannot replace the excluded entry. The default is an empty list, which preserves the existing behavior.

## Plugin Options

| Option | Required | Default | Description |
|--------|----------|---------|-------------|
| `plugin` | Yes | - | Must be set to `slibonati.unbound.unbound_dynamic_inventory` |
| `unbound_server` | No | - | DNS server hostname or IP address. If not specified, reads from local file |
| `unbound_conf_path` | No | `/etc/unbound/unbound.conf` | Path to unbound.conf file |
| `unbound_user` | No | Current user | SSH user for remote access |
| `unbound_ssh_key` | No | - | Path to SSH private key for authentication |
| `unbound_ssh_port` | No | `22` | SSH port for remote access |
| `unbound_use_sudo` | No | `true` | Use sudo to read the config file |
| `unbound_group` | No | - | Group name to add all hosts to (if not specified, hosts are added to ungrouped) |
| `unbound_exclude_ips` | No | `[]` | List of IP address strings to exclude, including all their aliases |

## Testing

### Verify Collection Installation

```bash
ansible-galaxy collection list | grep slibonati
```

Expected output:
```
slibonati.unbound          1.0.1
```

### Check Plugin Availability

```bash
ansible-doc -t inventory -l | grep unbound
```

### Test the Inventory

```bash
# List all hosts
ansible-inventory -i unbound_inventory.yml --list

# Pretty JSON output (if jq is installed)
ansible-inventory -i unbound_inventory.yml --list | jq

# Graph view
ansible-inventory -i unbound_inventory.yml --graph

# View specific host
ansible-inventory -i unbound_inventory.yml --host <hostname>

# Verbose output for debugging
ansible-inventory -i unbound_inventory.yml --list -v
```

### Verify Hosts

```bash
# Count hosts
ansible-inventory -i unbound_inventory.yml --list | jq '.all.hosts | length'

# List all hostnames
ansible-inventory -i unbound_inventory.yml --list | jq -r '.all.hosts[]'

# Check host variables (IP addresses)
ansible-inventory -i unbound_inventory.yml --list | jq '._meta.hostvars'
```

## Example Output

```json
{
    "_meta": {
        "hostvars": {
            "web1.example.com": {
                "ansible_host": "192.168.1.10"
            },
            "web2.example.com": {
                "ansible_host": "192.168.1.20"
            }
        }
    },
    "all": {
        "children": ["ungrouped"],
        "hosts": [
            "web1.example.com",
            "web2.example.com"
        ]
    },
    "ungrouped": {
        "hosts": [
            "web1.example.com",
            "web2.example.com"
        ]
    }
}
```

## Using with Ansible Playbooks

```bash
ansible-playbook -i unbound_inventory.yml playbook.yml
```

The plugin automatically sets the `ansible_host` variable for each host, so Ansible will connect to the correct IP address.

## Troubleshooting

### Plugin Not Found

If you see: `specifies unknown plugin 'slibonati.unbound.unbound_dynamic_inventory'`

1. **Rebuild and reinstall:**
   ```bash
   ansible-galaxy collection build --force
   ansible-galaxy collection install slibonati-unbound-*.tar.gz -f
   ```

2. **Clear Ansible cache:**
   ```bash
   rm -rf ~/.ansible/cache
   ```

3. **Verify plugin file exists:**
   ```bash
   ls -la ~/.ansible/collections/ansible_collections/slibonati/unbound/plugins/inventory/
   ```

### SSH Connection Issues

Test SSH manually first:
```bash
ssh -i ~/.ssh/id_rsa user@dns-server "cat /etc/unbound/unbound.conf"
```

### No Hosts Found

Check if unbound.conf has local-data entries:
```bash
grep "local-data:" /path/to/unbound.conf | grep "IN A"
```

The plugin looks for patterns like:
```
local-data: "hostname.example.com. IN A 192.168.1.10"
```

### Permission Denied

Ensure you have read access to the config file:
```bash
ls -l /etc/unbound/unbound.conf
```

For remote access, ensure the SSH user has appropriate permissions or use `unbound_use_sudo: true`.

## How It Works

1. The plugin reads the Unbound configuration file (either locally or via SSH)
2. It extracts all `local-data` A records using regex pattern matching
3. It filters out records pointing to any address in `unbound_exclude_ips`
4. It deduplicates hosts by IP address, preferring FQDNs over short hostnames
5. It creates Ansible inventory entries with the hostname and sets `ansible_host` to the IP address

## Unbound Configuration Format

The plugin expects `local-data` entries in your `unbound.conf` file in this format:

```
local-data: "hostname.example.com. IN A 192.168.1.10"
local-data: "another.host.com. IN A 192.168.1.20"
```

## License

MIT

## Author

stevelibonati@yahoo.com

## Repository

- **Ansible Galaxy**: https://galaxy.ansible.com/ui/repo/published/slibonati/unbound/
- **GitHub**: https://github.com/slibonati/ansible-inventory-unbound
- **Issues**: https://github.com/slibonati/ansible-inventory-unbound/issues

