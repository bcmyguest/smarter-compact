# OpenShell image for the long-run benchmark: Claude Code, Node, LiteLLM and pytest. Build: see README.md.
FROM localhost/openshell-sandbox:pytest-trial
ARG LITELLM
ENV UV_PYTHON_DOWNLOADS=automatic UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy
COPY bin/claude bin/node /usr/local/bin/
RUN uv venv --managed-python --python 3.13 /opt/venv \
 && VIRTUAL_ENV=/opt/venv uv pip install --no-cache "litellm[proxy]==$LITELLM" numpy tokenizers pytest \
 && chmod -R a+rX /opt
ENV PATH=/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
