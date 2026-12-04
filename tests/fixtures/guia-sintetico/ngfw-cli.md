Guia SINTÉTICO para testes automatizados. NÃO é o PAN-OS CLI Quick Start e não documenta nada:
contém só as formas mínimas que a fixture panorama_deps.xml gera, no mesmo layout de seções que
panorama_cleanup/cli_reference.py lê. Serve para exercitar a Etapa 7 (geração, APROVADO e
REPROVADO.txt) em qualquer clone; a validação real da sintaxe continua exigindo o guia oficial.

PAN-OS 11.1 CLI Ops Command Hierarchy
test security-policy-match from <value> to <value> source <ip/netmask> destination <ip/netmask> destination-port <1-65535> protocol <1-255> application <value>
test nat-policy-match from <value> to <value> source <ip/netmask> destination <ip/netmask> destination-port <1-65535> protocol <1-255>

PAN-OS 11.1 Configure CLI Command Hierarchy
set shared address <name> ip-netmask <ip/netmask>

PAN-OS 12.1 Configure CLI Command Hierarchy
set shared address <name> ip-netmask <ip/netmask>
set shared address <name> description <value>
set shared address <name> tag [ <tag1> <tag2>... ]
set shared address-group <name> static [ <static1> <static2>... ]
set shared address-group <name> description <value>
set shared service <name> protocol tcp port <value>
set shared service <name> protocol udp port <value>
set shared application-group <name> members [ <member1> <member2>... ]
set shared application-filter <name> risk [ <risk1> <risk2>... ]
set device-group <name> address <name> ip-netmask <ip/netmask>
set device-group <name> address-group <name> static [ <static1> <static2>... ]
set device-group <name> application-group <name> members [ <member1> <member2>... ]
set device-group <name> application-filter <name> risk [ <risk1> <risk2>... ]
set device-group <name> post-rulebase security rules <name> source [ <source1> <source2>... ]
set device-group <name> post-rulebase security rules <name> destination [ <destination1> <destination2>... ]
set device-group <name> pre-rulebase security rules <name> source [ <source1> <source2>... ]
set device-group <name> pre-rulebase security rules <name> destination [ <destination1> <destination2>... ]
