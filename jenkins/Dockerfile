# Our own Jenkins: the official one, plus the few plugins and tools that the pipeline needs.
FROM jenkins/jenkins:lts-jdk21
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
RUN jenkins-plugin-cli --plugins \
    configuration-as-code credentials-binding git job-dsl pipeline-graph-view plain-credentials workflow-aggregator
COPY jenkins.yaml /usr/share/jenkins/jenkins.yaml
# All settings are in jenkins.yaml, so the setup questions are not needed.
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/jenkins.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx512m"
# Jenkins must be able to build images with the laptop's Docker. Whoever can do that controls the
# laptop, with or without root in here, so Jenkins only answers on this laptop.
USER root
