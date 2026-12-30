#!/bin/bash
# A throwaway OpenVPN server for test_connection.py: server.sh start DIR | stop
set -e
name=openvpn-panel-test
case $1 in
start)
  cd "$2"
  docker image inspect $name >/dev/null 2>&1 ||
    printf 'FROM alpine:3\nRUN for n in 1 2 3 4 5; do apk add --no-cache openvpn && exit 0; sleep 2; done; exit 1\n' |
    docker build -q --network host -t $name - >/dev/null
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=test-ca -keyout ca.key -out ca.pem 2>/dev/null
  for who in server client; do
    openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=$who -keyout $who.key -out $who.csr 2>/dev/null
    openssl x509 -req -in $who.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -out $who.pem 2>/dev/null
  done
  # The password file is compared byte for byte, so nothing on the way may change it.
  cat >check.sh <<'CHECK'
#!/bin/sh
head -n1 "$1" >>/w/attempts
printf '%s\n%s\n' "$(cat /w/user)" "$(cat /w/password)" | cmp -s - "$1"
CHECK
  chmod 755 check.sh; chmod 644 ./*.key; : >attempts; chmod 666 attempts
  docker run -d --name $name --cap-add NET_ADMIN --device /dev/net/tun -p 127.0.0.1:51194:1194/udp -v "$PWD:/w" $name openvpn --dev tun --proto udp --port 1194 --server 10.213.77.0 255.255.255.0 --topology subnet \
      --ca /w/ca.pem --cert /w/server.pem --key /w/server.key --dh none --keepalive 5 20 \
      --script-security 2 --auth-user-pass-verify /w/check.sh via-file >/dev/null
  for _ in $(seq 20); do
    docker logs $name 2>&1 | grep -q 'Initialization Sequence Completed' && exit 0
    [ "$(docker inspect -f "{{.State.Running}}" $name)" = true ] || break
    sleep 1
  done
  docker logs $name >&2; docker rm -f $name >/dev/null; exit 1 ;;
stop) docker rm -f $name >/dev/null 2>&1 || true ;;
esac
