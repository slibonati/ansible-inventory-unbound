#!/usr/bin/env python3
"""
Dynamic inventory plugin for Unbound DNS config.

Extracts hosts from Unbound configuration files (unbound.conf) by reading
the configuration from a running Unbound DNS server. This allows Ansible
to use all hosts defined in your Unbound DNS configuration as an inventory source.

Requirements:
  - Unbound DNS server running
  - SSH access to the DNS server (if remote) OR local file access
  - Python 3

Author: stevelibonati@yahoo.com
"""

from __future__ import annotations
import os
import re
import subprocess
from ansible.plugins.inventory import BaseInventoryPlugin
from ansible.errors import AnsibleParserError

DOCUMENTATION = r'''
plugin: unbound_dynamic_inventory
short_description: Dynamic inventory plugin that reads hosts from Unbound DNS configuration
description:
    - Reads hosts from Unbound configuration files by extracting local-data A records
    - Extracts hostnames and IPs from unbound.conf files on a running DNS server
    - Deduplicates hosts by IP (prefers FQDNs over short hostnames)
    - Supports reading from local file or remote server via SSH
options:
    plugin:
        description: Name of the plugin, this should be set to 'slibonati.unbound.unbound_dynamic_inventory' in the inventory file.
        required: true
        choices: ['unbound_dynamic_inventory', 'slibonati.unbound.unbound_dynamic_inventory']
    unbound_server:
        description: DNS server hostname or IP address. If not specified, reads from local file.
        required: false
        type: str
    unbound_conf_path:
        description: Path to unbound.conf file on the DNS server (defaults to /etc/unbound/unbound.conf)
        required: false
        default: /etc/unbound/unbound.conf
        type: path
    unbound_user:
        description: SSH user for remote access (optional, uses current user if not specified)
        required: false
        type: str
    unbound_ssh_key:
        description: Path to SSH private key for authentication (optional)
        required: false
        type: path
    unbound_ssh_port:
        description: SSH port for remote access (defaults to 22)
        required: false
        default: 22
        type: int
    unbound_use_sudo:
        description: Use sudo to read the config file (defaults to true)
        required: false
        default: true
        type: bool
    unbound_group:
        description: Group name to add all hosts to (optional, if not specified hosts are added to ungrouped)
        required: false
        type: str
    unbound_exclude_ips:
        description: IP addresses to exclude, including every DNS name pointing to those addresses.
        required: false
        type: list
        elements: str
        default: []
author:
    - stevelibonati@yahoo.com
'''

EXAMPLES = r'''
# Example 1: Local unbound.conf file (Ansible running on DNS server)
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_conf_path: /etc/unbound/unbound.conf

# Example 2: Remote DNS server via SSH (with sudo)
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_server: dns.example.com
unbound_conf_path: /etc/unbound/unbound.conf
unbound_user: ansible
unbound_ssh_key: ~/.ssh/id_rsa
unbound_use_sudo: true

# Example 3: Remote DNS server with custom SSH port and no sudo
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_server: 192.168.1.10
unbound_conf_path: /etc/unbound/unbound.conf
unbound_user: unbound
unbound_ssh_port: 2222
unbound_use_sudo: false

# Example 4: Add all hosts to a custom group
---
plugin: slibonati.unbound.unbound_dynamic_inventory
unbound_conf_path: /etc/unbound/unbound.conf
unbound_group: unbound_hosts

# Use with ansible-playbook:
# ansible-playbook -i unbound_inventory.yml playbook.yml
'''

class InventoryModule(BaseInventoryPlugin):
    NAME = 'slibonati.unbound.unbound_dynamic_inventory'

    def verify_file(self, path):
        """Return true/false if this is a valid file for this plugin to consume"""
        if super(InventoryModule, self).verify_file(path):
            # Must end with .yml or .yaml
            return path.endswith(('yaml', 'yml'))
        return False

    def _read_from_remote(self, server, conf_path, user=None, ssh_key=None, ssh_port=22, use_sudo=True):
        """Read unbound.conf from remote DNS server via SSH"""
        try:
            # Build SSH command
            ssh_cmd = ['ssh']
            
            # Add SSH key if provided
            if ssh_key:
                ssh_key = os.path.expanduser(ssh_key)
                if not os.path.exists(ssh_key):
                    raise AnsibleParserError(f"unbound: SSH key not found: {ssh_key}")
                ssh_cmd.extend(['-i', ssh_key])
            
            # Add SSH port
            ssh_cmd.extend(['-p', str(ssh_port)])
            
            # Disable strict host key checking for automation (users can override via SSH config)
            ssh_cmd.extend(['-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null'])
            
            # Add user if specified
            if user:
                ssh_target = f"{user}@{server}"
            else:
                ssh_target = server
            
            # Build command to read the config file (use sudo if requested)
            if use_sudo:
                read_cmd = f"sudo cat {conf_path}"
            else:
                read_cmd = f"cat {conf_path}"
            
            # Add command to read the config file
            ssh_cmd.append(ssh_target)
            ssh_cmd.append(read_cmd)
            
            # Execute SSH command
            result = subprocess.run(
                ssh_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                raise AnsibleParserError(
                    f"unbound: Failed to read config from {server}: {result.stderr.strip()}"
                )
            
            return result.stdout
            
        except subprocess.TimeoutExpired:
            raise AnsibleParserError(f"unbound: SSH connection to {server} timed out")
        except FileNotFoundError:
            raise AnsibleParserError("unbound: SSH command not found. Please ensure SSH is installed.")
        except Exception as e:
            raise AnsibleParserError(f"unbound: Error reading from remote server: {e}")

    def _read_from_local(self, conf_path):
        """Read unbound.conf from local file"""
        conf_path = os.path.expanduser(conf_path)
        
        if not os.path.exists(conf_path):
            raise AnsibleParserError(f"unbound: Configuration file not found: {conf_path}")
        
        if not os.access(conf_path, os.R_OK):
            raise AnsibleParserError(f"unbound: No read permission for configuration file: {conf_path}")
        
        try:
            with open(conf_path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
        except Exception as e:
            raise AnsibleParserError(f"unbound: Failed to read configuration file: {e}")

    def parse(self, inventory, loader, path, cache=True):
        """Parse the inventory file and populate inventory"""
        super(InventoryModule, self).parse(inventory, loader, path)
        
        # Load configuration from inventory file
        config = loader.load_from_file(path) or {}
        
        server = config.get('unbound_server')
        conf_path = config.get('unbound_conf_path', '/etc/unbound/unbound.conf')
        user = config.get('unbound_user')
        ssh_key = config.get('unbound_ssh_key')
        ssh_port = config.get('unbound_ssh_port', 22)
        use_sudo = config.get('unbound_use_sudo', True)
        group_name = config.get('unbound_group')
        exclude_ips = config.get('unbound_exclude_ips', [])
        if not isinstance(exclude_ips, list) or any(not isinstance(ip, str) for ip in exclude_ips):
            raise AnsibleParserError('unbound: unbound_exclude_ips must be a list of IP address strings')
        exclude_ips = set(exclude_ips)
        
        # Read configuration from remote server or local file
        if server:
            # Read from remote server via SSH
            config_text = self._read_from_remote(server, conf_path, user, ssh_key, ssh_port, use_sudo)
        else:
            # Read from local file
            config_text = self._read_from_local(conf_path)
        
        # Extract hosts from unbound config
        # Pattern: local-data: "hostname. IN A 192.168.1.x"
        # Exclude commented lines (lines that have # before local-data:)
        pattern = re.compile(
            r'^(?![^#]*#\s*local-data:).*local-data:\s+"([^"]+?)\.?\s+IN\s+A\s+([0-9\.]+)"',
            re.MULTILINE
        )
        
        matches = pattern.findall(config_text)
        if not matches:
            # No hosts found - create empty inventory
            return
        
        # Collect host entries
        host_entries = []
        for match in matches:
            hostname = match[0].rstrip('.')  # Remove trailing dot
            ip = match[1]
            if ip in exclude_ips:
                continue
            host_entries.append({'hostname': hostname, 'ip': ip})
        
        # Deduplicate by IP (prefer FQDNs - sort reverse so FQDNs come first)
        seen_ips = {}
        unique_hosts = []
        
        # Sort by hostname in reverse (FQDNs come before short names)
        for entry in sorted(host_entries, key=lambda x: x['hostname'], reverse=True):
            ip = entry['ip']
            if ip not in seen_ips:
                seen_ips[ip] = entry
                unique_hosts.append(entry)
        
        # Add hosts to inventory
        for entry in unique_hosts:
            hostname = entry['hostname']
            ip = entry['ip']
            
            if group_name:
                # Add group if it doesn't exist
                if group_name not in self.inventory.groups:
                    self.inventory.add_group(group_name)
                self.inventory.add_host(hostname, group=group_name)
            else:
                self.inventory.add_host(hostname)
            
            self.inventory.set_variable(hostname, 'ansible_host', ip)
