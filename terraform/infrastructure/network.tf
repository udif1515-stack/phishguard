locals {
  name = "phishguard-demo"
  zones = {
    for index, zone in var.availability_zones : zone => index
  }
}

resource "aws_vpc" "demo" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = local.name }
}

resource "aws_internet_gateway" "public" {
  vpc_id = aws_vpc.demo.id

  tags = { Name = "${local.name}-igw" }
}

resource "aws_subnet" "public" {
  for_each = local.zones

  vpc_id                  = aws_vpc.demo.id
  availability_zone       = each.key
  cidr_block              = cidrsubnet(aws_vpc.demo.cidr_block, 8, each.value)
  map_public_ip_on_launch = true

  tags = { Name = "${local.name}-public-${each.key}" }
}

resource "aws_subnet" "database" {
  for_each = local.zones

  vpc_id                  = aws_vpc.demo.id
  availability_zone       = each.key
  cidr_block              = cidrsubnet(aws_vpc.demo.cidr_block, 8, 16 + each.value)
  map_public_ip_on_launch = false

  tags = { Name = "${local.name}-db-${each.key}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.demo.id

  # Public IPv4 reachability for the future ALB and outbound application traffic.
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.public.id
  }

  tags = { Name = "${local.name}-public" }
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

# Only the automatic local VPC route. Databases need no internet path.
resource "aws_route_table" "database" {
  vpc_id = aws_vpc.demo.id

  tags = { Name = "${local.name}-db" }
}

resource "aws_route_table_association" "database" {
  for_each = aws_subnet.database

  subnet_id      = each.value.id
  route_table_id = aws_route_table.database.id
}
