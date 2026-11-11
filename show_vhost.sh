#!/bin/bash
# Показывает структуру server/location в vhost-конфиге
grep -n -E 'server \{|listen |location |client_max_body_size|proxy_pass' \
  /etc/nginx/beadmin/conf.d/control.wngs.by.conf
