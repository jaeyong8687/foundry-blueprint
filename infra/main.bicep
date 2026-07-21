// Blueprint web demo — subscription-scope entry point.
// Creates the resource group, then deploys all resources into it via the resources module.
targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the azd environment — used to derive resource names and tag the group.')
param environmentName string

@minLength(1)
@description('Primary Azure region for all resources.')
param location string

@secure()
@description('Optional GitHub Models token for the adaptive LLM interview. Leave empty to run the demo with the scripted interview fallback (no secret).')
param githubToken string = ''

@description('Azure OpenAI realtime endpoint for the voice interview. Empty disables voice.')
param azureVoiceEndpoint string = ''

@description('Azure OpenAI realtime deployment name for voice. Empty disables voice.')
param azureVoiceDeployment string = ''

@description('Realtime output voice name (optional; the app defaults to "marin").')
param azureVoiceVoice string = ''

@secure()
@description('Azure OpenAI realtime API key for voice. Empty disables voice.')
param azureVoiceKey string = ''

var tags = { 'azd-env-name': environmentName }

resource rg 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module resources './modules/resources.bicep' = {
  name: 'resources'
  scope: rg
  params: {
    environmentName: environmentName
    location: location
    tags: tags
    githubToken: githubToken
    azureVoiceEndpoint: azureVoiceEndpoint
    azureVoiceDeployment: azureVoiceDeployment
    azureVoiceVoice: azureVoiceVoice
    azureVoiceKey: azureVoiceKey
  }
}

// azd reads UPPERCASE outputs as environment variables.
output AZURE_RESOURCE_GROUP string = rg.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = resources.outputs.containerRegistryEndpoint
output WEB_URL string = resources.outputs.webUrl
